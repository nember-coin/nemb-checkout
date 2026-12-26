<?php
defined( 'ABSPATH' ) || exit;

/**
 * Keeps orders in step with their invoices.
 *
 * A notification is only a hint to look. The state always comes from the
 * checkout server, for invoices this shop created itself.
 */
class Nemb_Checkout_Orders {
	const META_INVOICES = '_nemb_checkout_invoices';
	const META_PAID     = '_nemb_checkout_paid_invoice';
	const META_NOTED    = '_nemb_checkout_noted';
	const CHECK_HOOK    = 'nemb_checkout_check_order';
	const MAX_CHECKS    = 16;

	public static function init() {
		add_action( 'woocommerce_api_nemb_checkout', array( __CLASS__, 'handle_notification' ) );
		add_action( self::CHECK_HOOK, array( __CLASS__, 'handle_scheduled_check' ), 10, 2 );
		add_action( 'template_redirect', array( __CLASS__, 'handle_customer_return' ), 5 );
	}

	public static function notification_url( WC_Order $order ) {
		return add_query_arg(
			array(
				'order' => $order->get_id(),
				'key'   => $order->get_order_key(),
			),
			WC()->api_request_url( 'nemb_checkout' )
		);
	}

	public static function invoice_ids( WC_Order $order ) {
		return array_values( array_filter( (array) $order->get_meta( self::META_INVOICES ), array( 'Nemb_Checkout_Api', 'is_id' ) ) );
	}

	/** The checkout server calls this address. It does not repeat a failed call, so checks are also scheduled. */
	public static function handle_notification() {
		// phpcs:disable WordPress.Security.NonceVerification.Recommended -- called by a server, checked with the order key.
		$order_id = isset( $_GET['order'] ) ? absint( $_GET['order'] ) : 0;
		$key      = isset( $_GET['key'] ) ? sanitize_text_field( wp_unslash( $_GET['key'] ) ) : '';
		// phpcs:enable
		try {
			$known = self::sync( $order_id, $key );
		} catch ( Exception $e ) {
			self::log( $order_id, $e->getMessage() );
			wp_send_json( array( 'ok' => false ), 503 );
		}
		wp_send_json( array( 'ok' => $known ), $known ? 200 : 404 );
	}

	public static function schedule_check( $order_id, $attempt = 1 ) {
		if ( $attempt <= self::MAX_CHECKS && function_exists( 'as_schedule_single_action' ) ) {
			as_schedule_single_action( time() + 5 * MINUTE_IN_SECONDS * $attempt, self::CHECK_HOOK, array( $order_id, $attempt ), 'nemb-checkout' );
		}
	}

	public static function handle_scheduled_check( $order_id, $attempt ) {
		$order = wc_get_order( $order_id );
		if ( ! $order || $order->get_meta( self::META_PAID ) ) {
			return;
		}
		try {
			self::sync( $order_id, $order->get_order_key() );
		} catch ( Exception $e ) {
			self::log( $order_id, $e->getMessage() );
		}
		self::schedule_check( $order_id, $attempt + 1 );
	}

	/** When the customer comes back, show the current state even if the notification got lost. */
	public static function handle_customer_return() {
		if ( ! is_order_received_page() ) {
			return;
		}
		$order_id = absint( get_query_var( 'order-received' ) );
		$key      = isset( $_GET['key'] ) ? sanitize_text_field( wp_unslash( $_GET['key'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Recommended
		$order    = $order_id ? wc_get_order( $order_id ) : false;
		if ( ! $order instanceof WC_Order || Nemb_Checkout_Gateway::ID !== $order->get_payment_method() || $order->is_paid() ) {
			return;
		}
		try {
			self::sync( $order_id, $key );
		} catch ( Exception $e ) {
			self::log( $order_id, $e->getMessage() );
		}
	}

	/**
	 * @return bool false when the order or its key is unknown.
	 * @throws Exception When the checkout server gives no usable answer.
	 */
	public static function sync( $order_id, $key ) {
		global $wpdb;
		// Notifications for "paid" and "complete" can arrive together. Handle one at a time.
		$lock = 'nemb_checkout_' . get_current_blog_id() . '_' . $order_id;
		if ( ! $wpdb->get_var( $wpdb->prepare( 'SELECT GET_LOCK(%s, 10)', $lock ) ) ) {
			throw new Exception( 'The order is busy.' );
		}
		try {
			clean_post_cache( $order_id );
			$order = $order_id ? wc_get_order( $order_id ) : false;
			if ( ! $order instanceof WC_Order || '' === $key || ! hash_equals( $order->get_order_key(), $key ) ) {
				return false;
			}
			$ids = self::invoice_ids( $order );
			if ( ! $ids ) {
				return false;
			}
			$gateway = new Nemb_Checkout_Gateway();
			$api     = $gateway->api();
			$error   = null;
			foreach ( $ids as $id ) {
				try {
					$invoice = $api->get_invoice( $id );
				} catch ( Exception $e ) {
					$error = $e; // One missing invoice must not hide a payment to another.
					continue;
				}
				self::apply( $order, $invoice, $gateway );
			}
			if ( $error ) {
				throw $error;
			}
			return true;
		} finally {
			$wpdb->get_var( $wpdb->prepare( 'SELECT RELEASE_LOCK(%s)', $lock ) );
		}
	}

	private static function apply( WC_Order $order, array $invoice, Nemb_Checkout_Gateway $gateway ) {
		$id     = $invoice['id'];
		$status = isset( $invoice['status'] ) ? $invoice['status'] : '';
		$paid   = $order->get_meta( self::META_PAID );
		if ( $paid === $id ) {
			return;
		}

		if ( 'complete' === $status ) {
			if ( $paid || $order->is_paid() ) {
				/* translators: %s: invoice ID */
				self::note_once( $order, 'twice-' . $id, sprintf( __( 'This order is already paid, but NEMB invoice %s was paid too. Consider returning that payment.', 'nemb-checkout-woocommerce' ), $id ) );
				return;
			}
			$problem = self::mismatch( $order, $invoice, $gateway );
			if ( $problem ) {
				self::hold( $order, 'mismatch-' . $id, $problem );
				return;
			}
			if ( $order->has_status( array( 'refunded', 'trash' ) ) ) {
				/* translators: %s: invoice ID */
				self::note_once( $order, 'closed-' . $id, sprintf( __( 'NEMB invoice %s was paid after the order was closed.', 'nemb-checkout-woocommerce' ), $id ) );
				return;
			}
			$hashes = isset( $invoice['tx_hashes'] ) && is_array( $invoice['tx_hashes'] ) ? $invoice['tx_hashes'] : array();
			$order->update_meta_data( self::META_PAID, $id );
			$order->save();
			$order->payment_complete( $hashes ? sanitize_text_field( (string) $hashes[0] ) : $id );
			if ( ! $order->is_paid() ) {
				/* translators: %s: invoice ID */
				$order->add_order_note( sprintf( __( 'NEMB invoice %s is paid in full, but the order status did not allow marking the order as paid.', 'nemb-checkout-woocommerce' ), $id ) );
			}
			return;
		}

		if ( $paid || $order->is_paid() ) {
			return;
		}
		if ( in_array( $status, array( 'paid', 'unconfirmed', 'confirmed' ), true ) ) {
			self::hold( $order, 'seen-' . $id, __( 'NEMB payment received, waiting for confirmations.', 'nemb-checkout-woocommerce' ) );
			return;
		}
		$partial = isset( $invoice['exception_status'] ) && 'paid_partial' === $invoice['exception_status'];
		if ( in_array( $status, array( 'expired', 'invalid' ), true ) && ( $partial || 'invalid' === $status ) ) {
			/* translators: 1: invoice ID, 2: amount received */
			self::hold( $order, 'problem-' . $id, sprintf( __( 'NEMB invoice %1$s was not paid in full or was not confirmed in time (received: %2$s). Check it on the checkout server before you send the order.', 'nemb-checkout-woocommerce' ), $id, sanitize_text_field( (string) ( isset( $invoice['sent_amount'] ) ? $invoice['sent_amount'] : '0' ) ) ) );
		}
	}

	/** @return string Empty when the invoice belongs to this order and is for its full total. */
	public static function mismatch( WC_Order $order, array $invoice, Nemb_Checkout_Gateway $gateway ) {
		$same = isset( $invoice['store_id'], $invoice['order_id'], $invoice['price'], $invoice['currency'] )
			&& $gateway->store_id() === $invoice['store_id']
			&& (string) $order->get_id() === (string) $invoice['order_id'];
		if ( ! $same ) {
			/* translators: %s: invoice ID */
			return sprintf( __( 'NEMB invoice %s does not belong to this order.', 'nemb-checkout-woocommerce' ), $invoice['id'] );
		}
		if ( strtoupper( $invoice['currency'] ) !== strtoupper( $order->get_currency() ) || abs( (float) $invoice['price'] - (float) $order->get_total() ) > 0.000000001 ) {
			/* translators: 1: invoice ID, 2: price, 3: currency */
			return sprintf( __( 'NEMB invoice %1$s is for %2$s %3$s, which is not the order total.', 'nemb-checkout-woocommerce' ), $invoice['id'], sanitize_text_field( (string) $invoice['price'] ), sanitize_text_field( $invoice['currency'] ) );
		}
		return '';
	}

	private static function hold( WC_Order $order, $event, $text ) {
		if ( ! self::is_new_event( $order, $event ) ) {
			return;
		}
		if ( $order->has_status( array( 'pending', 'failed', 'cancelled' ) ) ) {
			$order->update_status( 'on-hold', $text . ' ' );
		} else {
			$order->add_order_note( $text );
			$order->save();
		}
	}

	private static function note_once( WC_Order $order, $event, $text ) {
		if ( self::is_new_event( $order, $event ) ) {
			$order->add_order_note( $text );
			$order->save();
		}
	}

	private static function is_new_event( WC_Order $order, $event ) {
		$noted = array_filter( (array) $order->get_meta( self::META_NOTED ) );
		if ( in_array( $event, $noted, true ) ) {
			return false;
		}
		$noted[] = $event;
		$order->update_meta_data( self::META_NOTED, $noted );
		return true;
	}

	public static function log( $order_id, $message ) {
		wc_get_logger()->error( 'Order ' . (int) $order_id . ': ' . $message, array( 'source' => 'nemb-checkout' ) );
	}
}

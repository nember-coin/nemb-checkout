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
	const GROUP         = 'nemb-checkout';
	const RESUME_OPTION = 'nemb_checkout_resume';
	const CHECK_FOR     = 14 * DAY_IN_SECONDS;
	const BUSY          = 2;
	const SESSION       = 'nemb_checkout_orders';

	public static function init() {
		add_action( 'woocommerce_api_nemb_checkout', array( __CLASS__, 'handle_notification' ) );
		add_action( self::CHECK_HOOK, array( __CLASS__, 'handle_scheduled_check' ) );
		add_action( 'template_redirect', array( __CLASS__, 'handle_customer_return' ), 5 );
		add_action( 'wp_loaded', array( __CLASS__, 'resume_checks' ) );
		add_filter( 'woocommerce_order_actions', array( __CLASS__, 'add_order_action' ), 10, 2 );
		add_action( 'woocommerce_order_action_nemb_checkout_check', array( __CLASS__, 'handle_order_action' ) );
		add_filter( 'woocommerce_order_email_verification_grace_period', array( __CLASS__, 'always_verify_email' ), 10, 2 );
	}

	/**
	 * Anyone with the invoice link can read the return address, which has the order key. For the first
	 * minutes WooCommerce shows the customer's address to anyone with that key. Not for these orders:
	 * a guest in another browser has to enter the email of the order.
	 */
	public static function always_verify_email( $seconds, $order = null ) {
		if ( ! $order instanceof WC_Order || ! self::invoices( $order ) || ( WC()->session && in_array( $order->get_id(), (array) WC()->session->get( self::SESSION, array() ), true ) ) ) {
			return $seconds;
		}
		return 0;
	}

	/** The browser that went to the payment page can see its order when it comes back. */
	public static function remember_customer( $order_id ) {
		if ( WC()->session ) {
			$known = array_diff( (array) WC()->session->get( self::SESSION, array() ), array( $order_id ) );
			WC()->session->set( self::SESSION, array_slice( array_merge( $known, array( (int) $order_id ) ), -10 ) );
		}
	}

	/** Anyone with the invoice link can read this address, so it has its own key, not the order key. */
	public static function notification_url( WC_Order $order ) {
		return add_query_arg(
			array(
				'order' => $order->get_id(),
				'token' => self::token( $order->get_id() ),
			),
			WC()->api_request_url( 'nemb_checkout' )
		);
	}

	private static function token( $order_id ) {
		return hash_hmac( 'sha256', 'nemb_checkout|' . get_current_blog_id() . '|' . $order_id, wp_salt( 'auth' ) );
	}

	/** @return array[] The invoices of the order, oldest first: id, server, store and time. */
	public static function invoices( WC_Order $order ) {
		return array_values(
			array_filter(
				(array) $order->get_meta( self::META_INVOICES ),
				function ( $record ) {
					return is_array( $record ) && isset( $record['id'], $record['server'], $record['store'], $record['time'] ) && Nemb_Checkout_Api::is_id( $record['id'] );
				}
			)
		);
	}

	/**
	 * The invoices to ask about. After the shop has moved to another checkout server, the old one is
	 * believed for a limited time, or not at all when the owner says so: its domain can get a new owner.
	 */
	public static function trusted_invoices( WC_Order $order ) {
		$settings = (array) get_option( 'woocommerce_' . Nemb_Checkout_Gateway::ID . '_settings', array() );
		$server   = Nemb_Checkout_Api::clean_url( isset( $settings['server_url'] ) ? $settings['server_url'] : '' );
		$since    = isset( $settings['old_servers'] ) && 'no' === $settings['old_servers'] ? PHP_INT_MAX : time() - self::CHECK_FOR;
		return array_values(
			array_filter(
				self::invoices( $order ),
				function ( $record ) use ( $server, $since ) {
					return $record['server'] === $server || $record['time'] > $since;
				}
			)
		);
	}

	/** The checkout server calls this address. It does not repeat a failed call, so checks are also scheduled. */
	public static function handle_notification() {
		// phpcs:disable WordPress.Security.NonceVerification.Recommended -- called by a server, checked with its token.
		$order_id = isset( $_GET['order'] ) ? absint( $_GET['order'] ) : 0;
		$token    = isset( $_GET['token'] ) ? sanitize_text_field( wp_unslash( $_GET['token'] ) ) : '';
		// phpcs:enable
		if ( ! $order_id || ! hash_equals( self::token( $order_id ), $token ) ) {
			wp_send_json( array( 'ok' => false ), 404 );
		}
		try {
			$order = wc_get_order( $order_id );
			if ( $order instanceof WC_Order && $order->get_meta( self::META_PAID ) ) {
				self::check_soon( $order_id ); // Only a second payment can still matter.
			} else {
				self::sync( $order_id, 0 );
			}
		} catch ( Throwable $e ) {
			if ( self::BUSY === $e->getCode() ) {
				self::check_soon( $order_id );
				wp_send_json( array( 'ok' => true ) );
			}
			self::log( $order_id, $e->getMessage() );
			wp_send_json( array( 'ok' => false ), 503 );
		}
		wp_send_json( array( 'ok' => true ) );
	}

	/** One planned check per order. */
	public static function schedule_check( $order_id, $delay ) {
		if ( function_exists( 'as_schedule_single_action' ) ) {
			as_unschedule_all_actions( self::CHECK_HOOK, array( $order_id ), self::GROUP );
			as_schedule_single_action( time() + $delay, self::CHECK_HOOK, array( $order_id ), self::GROUP );
		}
	}

	/** For notifications that are not handled at once. Many of them lead to one check, and cannot push it away. */
	private static function check_soon( $order_id ) {
		$next = function_exists( 'as_next_scheduled_action' ) ? as_next_scheduled_action( self::CHECK_HOOK, array( $order_id ), self::GROUP ) : false;
		if ( ! is_int( $next ) || $next > time() + MINUTE_IN_SECONDS ) {
			self::schedule_check( $order_id, 30 );
		}
	}

	/** Looks again and again, less often as time goes on, until every invoice is settled. */
	public static function handle_scheduled_check( $order_id ) {
		$order = wc_get_order( $order_id );
		$all   = $order instanceof WC_Order ? self::invoices( $order ) : array();
		if ( ! $all ) {
			return;
		}
		$age = time() - (int) end( $all )['time'];
		if ( $age < self::CHECK_FOR ) {
			// Planned first, so that a crash below does not end the checks.
			self::schedule_check( $order_id, max( 5 * MINUTE_IN_SECONDS, min( 6 * HOUR_IN_SECONDS, (int) ( $age / 6 ) ) ) );
		}
		try {
			if ( self::sync( $order_id ) ) {
				as_unschedule_all_actions( self::CHECK_HOOK, array( $order_id ), self::GROUP );
			}
		} catch ( Throwable $e ) {
			self::log( $order_id, $e->getMessage() );
		}
	}

	/** Runs on activation. The checks themselves are planned on the next page load, when WooCommerce is ready. */
	public static function request_resume( $network_wide ) {
		foreach ( $network_wide && is_multisite() ? get_sites( array( 'fields' => 'ids', 'number' => 0 ) ) : array( get_current_blog_id() ) as $site ) {
			if ( is_multisite() ) {
				switch_to_blog( $site );
			}
			update_option( self::RESUME_OPTION, 1 );
			if ( is_multisite() ) {
				restore_current_blog();
			}
		}
	}

	/** Checks that were due while the plugin was off are lost. After activation, plan them again. */
	public static function resume_checks() {
		if ( ! get_option( self::RESUME_OPTION ) ) {
			return;
		}
		update_option( self::RESUME_OPTION, 0 );
		$ids = wc_get_orders(
			array(
				'limit'        => -1,
				'return'       => 'ids',
				'type'         => 'shop_order',
				'status'       => array( 'pending', 'on-hold', 'failed', 'cancelled' ),
				'date_created' => '>' . ( time() - self::CHECK_FOR ),
				'meta_key'     => self::META_INVOICES, // phpcs:ignore WordPress.DB.SlowDBQuery.slow_db_query_meta_key -- once, after activation.
				'meta_compare' => 'EXISTS',
			)
		);
		foreach ( $ids as $n => $id ) {
			self::schedule_check( $id, 10 + 2 * $n );
		}
	}

	public static function add_order_action( $actions, $order = null ) {
		if ( $order instanceof WC_Order && self::invoices( $order ) ) {
			$actions['nemb_checkout_check'] = __( 'Check NEMB payment', 'nemb-checkout-woocommerce' );
		}
		return $actions;
	}

	public static function handle_order_action( $order ) {
		try {
			self::sync( $order->get_id() );
		} catch ( Throwable $e ) {
			self::log( $order->get_id(), $e->getMessage() );
			/* translators: %s: error message */
			$order->add_order_note( sprintf( __( 'The NEMB payment could not be checked: %s', 'nemb-checkout-woocommerce' ), $e->getMessage() ) );
		}
	}

	/** When the customer comes back, show the current state even if the notification got lost. */
	public static function handle_customer_return() {
		if ( ! is_order_received_page() ) {
			return;
		}
		$order_id = absint( get_query_var( 'order-received' ) );
		$key      = isset( $_GET['key'] ) ? sanitize_text_field( wp_unslash( $_GET['key'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Recommended
		$order    = $order_id ? wc_get_order( $order_id ) : false;
		if ( ! $order instanceof WC_Order || '' === $key || ! hash_equals( $order->get_order_key(), $key ) || $order->is_paid() || ! self::invoices( $order ) ) {
			return;
		}
		try {
			self::sync( $order_id, 0 );
		} catch ( Throwable $e ) {
			if ( self::BUSY !== $e->getCode() ) {
				self::log( $order_id, $e->getMessage() );
			}
		}
	}

	/**
	 * Runs the callback with a freshly read order while no other request can change its payment.
	 *
	 * @param int $wait How many seconds to wait for another request. Strangers can repeat some requests, so those do not wait.
	 * @throws Exception When the order is busy or unknown.
	 */
	public static function locked( $order_id, callable $callback, $wait = 10 ) {
		global $wpdb;
		// Lock names belong to the whole database server and can have 64 characters.
		$lock = 'nemb_checkout_' . md5( DB_NAME . '|' . $wpdb->prefix . '|' . $order_id );
		if ( ! $wpdb->get_var( $wpdb->prepare( 'SELECT GET_LOCK(%s, %d)', $lock, $wait ) ) ) {
			throw new Exception( 'The order is busy.', self::BUSY );
		}
		try {
			$order = self::read_order( $order_id );
			if ( ! $order instanceof WC_Order ) {
				throw new Exception( 'The order does not exist.' );
			}
			return $callback( $order );
		} finally {
			$wpdb->get_var( $wpdb->prepare( 'SELECT RELEASE_LOCK(%s)', $lock ) );
		}
	}

	/** Reads the order from the database. Another request may have changed it since this one first read it. */
	private static function read_order( $order_id ) {
		clean_post_cache( $order_id );
		if ( class_exists( \Automattic\WooCommerce\Caches\OrderCache::class ) ) {
			wc_get_container()->get( \Automattic\WooCommerce\Caches\OrderCache::class )->remove( $order_id );
		}
		$store = WC_Data_Store::load( 'order' );
		if ( $store->has_callable( 'clear_cached_data' ) ) {
			$store->clear_cached_data( array( $order_id ) );
		}
		wp_cache_delete( WC_Order::generate_meta_cache_key( $order_id, 'orders' ), 'orders' );
		return wc_get_order( $order_id );
	}

	/**
	 * @return bool True when no invoice of the order can change any more.
	 * @throws Exception When the checkout server gives no usable answer.
	 */
	public static function sync( $order_id, $wait = 10 ) {
		return self::locked(
			$order_id,
			function ( WC_Order $order ) {
				$settled  = true;
				$complete = false;
				$error    = null;
				$down     = array();
				foreach ( self::trusted_invoices( $order ) as $record ) {
					if ( isset( $down[ $record['server'] ] ) ) {
						continue; // Do not wait for the same dead server again.
					}
					try {
						$invoice = ( new Nemb_Checkout_Api( $record['server'] ) )->get_invoice( $record['id'] );
					} catch ( Exception $e ) {
						// One missing invoice must not hide a payment to another.
						if ( Nemb_Checkout_Api::MISSING !== $e->getCode() ) {
							$error = $e;
						}
						if ( Nemb_Checkout_Api::UNREACHABLE === $e->getCode() ) {
							$down[ $record['server'] ] = true;
						}
						continue;
					}
					self::apply( $order, $invoice, $record );
					$settled  = $settled && in_array( $invoice['status'], array( 'complete', 'expired', 'invalid', 'refunded' ), true );
					$complete = $complete || 'complete' === $invoice['status'];
				}
				if ( $error ) {
					throw $error;
				}
				return $settled && ( ! $complete || $order->is_paid() );
			},
			$wait
		);
	}

	/** Call this only while the order is locked. */
	public static function apply( WC_Order $order, array $invoice, array $record ) {
		$id     = $invoice['id'];
		$status = $invoice['status'];
		$paid   = $order->get_meta( self::META_PAID );
		if ( $paid === $id ) {
			return;
		}
		$sent = sanitize_text_field( $invoice['sent_amount'] );

		if ( 'complete' === $status ) {
			if ( $paid ) {
				/* translators: 1: invoice ID, 2: ID of the invoice that paid the order */
				self::note_once( $order, 'twice-' . $id, sprintf( __( 'NEMB invoice %1$s was paid too, but invoice %2$s has already paid for this order. Consider returning the second payment.', 'nemb-checkout-woocommerce' ), $id, $paid ) );
				return;
			}
			if ( $order->is_paid() ) {
				// Someone marked the order as paid by hand, or it was paid in another way.
				$order->update_meta_data( self::META_PAID, $id );
				/* translators: 1: invoice ID, 2: price, 3: currency */
				$order->add_order_note( sprintf( __( 'NEMB invoice %1$s (%2$s %3$s) is complete. The order was already marked as paid. If you also received another payment for it, the customer has paid twice.', 'nemb-checkout-woocommerce' ), $id, sanitize_text_field( $invoice['price'] ), sanitize_text_field( $invoice['currency'] ) ) );
				$order->save();
				return;
			}
			$problem = self::mismatch( $order, $invoice, $record );
			if ( $problem ) {
				self::hold( $order, 'mismatch-' . $id, $problem );
				return;
			}
			if ( $order->has_status( array( 'refunded', 'trash' ) ) ) {
				/* translators: %s: invoice ID */
				self::note_once( $order, 'closed-' . $id, sprintf( __( 'NEMB invoice %s was paid after the order was closed.', 'nemb-checkout-woocommerce' ), $id ) );
				return;
			}
			$hashes = isset( $invoice['tx_hashes'] ) && is_array( $invoice['tx_hashes'] ) ? array_filter( $invoice['tx_hashes'], 'is_string' ) : array();
			// payment_complete() saves this together with the new status, so a crash leaves both or neither.
			$order->update_meta_data( self::META_PAID, $id );
			$order->payment_complete( $hashes ? sanitize_text_field( reset( $hashes ) ) : $id );
			if ( ! $order->is_paid() ) {
				$order->delete_meta_data( self::META_PAID );
				/* translators: %s: invoice ID */
				self::note_once( $order, 'refused-' . $id, sprintf( __( 'NEMB invoice %s is paid in full, but the order could not be marked as paid.', 'nemb-checkout-woocommerce' ), $id ) );
				return;
			}
			if ( 'paid_over' === $invoice['exception_status'] ) {
				/* translators: 1: invoice ID, 2: amount received */
				self::note_once( $order, 'over-' . $id, sprintf( __( 'The customer paid more than NEMB invoice %1$s asked for (received: %2$s). Consider returning the difference.', 'nemb-checkout-woocommerce' ), $id, $sent ) );
			}
			if ( self::unconfirmed( $invoice ) ) {
				/* translators: %s: invoice ID */
				self::note_once( $order, 'zero-' . $id, sprintf( __( 'The checkout server accepted NEMB invoice %s without waiting for confirmations. Such a payment can still disappear. Raise the transaction speed in the store settings of the checkout server.', 'nemb-checkout-woocommerce' ), $id ) );
			}
			return;
		}

		$partial = 'paid_partial' === $invoice['exception_status'];
		if ( ( 'expired' === $status && $partial ) || 'invalid' === $status ) {
			/* translators: 1: invoice ID, 2: amount received */
			$text = sprintf( __( 'NEMB invoice %1$s was not paid in full or was not confirmed in time (received: %2$s). Check it on the checkout server before you send the order or return the money.', 'nemb-checkout-woocommerce' ), $id, $sent );
			if ( $paid || $order->is_paid() ) {
				self::note_once( $order, 'problem-' . $id, $text );
			} else {
				// Anyone can send a tiny part of the price. That must not take the goods out of the stock.
				add_filter( 'woocommerce_payment_complete_reduce_order_stock', '__return_false', 99 );
				try {
					self::hold( $order, 'problem-' . $id, $text );
				} finally {
					remove_filter( 'woocommerce_payment_complete_reduce_order_stock', '__return_false', 99 );
				}
			}
			return;
		}
		if ( ! $paid && ! $order->is_paid() && in_array( $status, array( 'paid', 'unconfirmed', 'confirmed' ), true ) ) {
			self::hold( $order, 'seen-' . $id, __( 'NEMB payment received, waiting for confirmations.', 'nemb-checkout-woocommerce' ) );
		}
	}

	/** Whether the server completes this invoice as soon as it sees the payment. */
	private static function unconfirmed( array $invoice ) {
		foreach ( isset( $invoice['payments'] ) && is_array( $invoice['payments'] ) ? $invoice['payments'] : array() as $method ) {
			if ( isset( $method['id'], $method['required_confirmations'], $invoice['payment_id'] ) && $method['id'] === $invoice['payment_id'] ) {
				return 0 === (int) $method['required_confirmations'];
			}
		}
		return false;
	}

	/** @return string Empty when the invoice belongs to this order and is for its full total. */
	public static function mismatch( WC_Order $order, array $invoice, array $record ) {
		$same = isset( $invoice['store_id'], $invoice['order_id'], $invoice['price'], $invoice['currency'] )
			&& $record['store'] === $invoice['store_id']
			&& (string) $order->get_id() === (string) $invoice['order_id'];
		if ( ! $same ) {
			/* translators: %s: invoice ID */
			return sprintf( __( 'NEMB invoice %s does not belong to this order.', 'nemb-checkout-woocommerce' ), $invoice['id'] );
		}
		if ( strtoupper( $invoice['currency'] ) !== strtoupper( $order->get_currency() ) || ! self::same_amount( $invoice['price'], $order->get_total() ) ) {
			/* translators: 1: invoice ID, 2: price, 3: currency */
			return sprintf( __( 'NEMB invoice %1$s is for %2$s %3$s, which is not the order total.', 'nemb-checkout-woocommerce' ), $invoice['id'], sanitize_text_field( (string) $invoice['price'] ), sanitize_text_field( $invoice['currency'] ) );
		}
		return '';
	}

	public static function same_amount( $a, $b ) {
		return is_numeric( $a ) && is_numeric( $b ) && number_format( (float) $a, 8, '.', '' ) === number_format( (float) $b, 8, '.', '' );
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

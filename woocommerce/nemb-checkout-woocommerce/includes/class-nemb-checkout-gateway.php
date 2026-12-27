<?php
defined( 'ABSPATH' ) || exit;

class Nemb_Checkout_Gateway extends WC_Payment_Gateway {
	const ID = 'nemb_checkout';

	public function __construct() {
		$this->id                 = self::ID;
		$this->method_title       = __( 'Nember (NEMB)', 'nemb-checkout-woocommerce' );
		$this->method_description = __( 'Customers pay with NEMB on your own checkout server.', 'nemb-checkout-woocommerce' );
		$this->has_fields         = false;
		$this->supports           = array( 'products' );
		$this->init_form_fields();
		$this->init_settings();
		$this->title             = $this->get_option( 'title' );
		$this->description       = $this->get_option( 'description' );
		$this->order_button_text = __( 'Continue to payment', 'nemb-checkout-woocommerce' );
		if ( ! has_action( 'woocommerce_update_options_payment_gateways_' . $this->id ) ) {
			add_action( 'woocommerce_update_options_payment_gateways_' . $this->id, array( $this, 'save_settings' ) );
		}
	}

	public function init_form_fields() {
		$this->form_fields = array(
			'enabled'     => array(
				'title'   => __( 'Enable', 'nemb-checkout-woocommerce' ),
				'type'    => 'checkbox',
				'label'   => __( 'Accept NEMB', 'nemb-checkout-woocommerce' ),
				'default' => 'no',
			),
			'title'       => array(
				'title'   => __( 'Title', 'nemb-checkout-woocommerce' ),
				'type'    => 'text',
				'default' => __( 'Nember (NEMB)', 'nemb-checkout-woocommerce' ),
			),
			'description' => array(
				'title'   => __( 'Description', 'nemb-checkout-woocommerce' ),
				'type'    => 'textarea',
				'default' => __( 'Pay with NEMB from your wallet. You see the exact amount on the next page.', 'nemb-checkout-woocommerce' ),
			),
			'server_url'  => array(
				'title'       => __( 'Checkout server', 'nemb-checkout-woocommerce' ),
				'type'        => 'text',
				'placeholder' => 'https://pay.example.com',
				'description' => __( 'The address of your NEMB checkout server.', 'nemb-checkout-woocommerce' ),
			),
			'store_id'    => array(
				'title'       => __( 'Store ID', 'nemb-checkout-woocommerce' ),
				'type'        => 'text',
				'description' => __( 'From the admin panel of the checkout server, under Stores.', 'nemb-checkout-woocommerce' ),
			),
			'old_servers' => array(
				'title'       => __( 'Previous server', 'nemb-checkout-woocommerce' ),
				'type'        => 'checkbox',
				'label'       => __( 'After a change of the address, accept payments to invoices of the previous server for 14 days', 'nemb-checkout-woocommerce' ),
				'description' => __( 'Turn this off if somebody else may control the previous server or its domain.', 'nemb-checkout-woocommerce' ),
				'default'     => 'yes',
			),
		);
	}

	public function validate_server_url_field( $key, $value ) {
		$url = esc_url_raw( Nemb_Checkout_Api::clean_url( wp_unslash( $value ) ) );
		if ( '' !== $url && ! Nemb_Checkout_Api::is_allowed_url( $url ) ) {
			WC_Admin_Settings::add_error( __( 'The checkout server address must start with https://.', 'nemb-checkout-woocommerce' ) );
			return $this->get_option( $key );
		}
		return $url;
	}

	public function validate_store_id_field( $key, $value ) {
		$value = trim( wp_unslash( (string) $value ) );
		if ( '' !== $value && ! Nemb_Checkout_Api::is_id( $value ) ) {
			WC_Admin_Settings::add_error( __( 'The store ID has only letters and numbers.', 'nemb-checkout-woocommerce' ) );
			return $this->get_option( $key );
		}
		return $value;
	}

	public function save_settings() {
		$this->process_admin_options();
		if ( ! $this->get_option( 'server_url' ) ) {
			return;
		}
		try {
			if ( ! in_array( 'nemb', (array) $this->api()->get_coins(), true ) ) {
				WC_Admin_Settings::add_error( __( 'The checkout server works, but it does not support NEMB.', 'nemb-checkout-woocommerce' ) );
			}
		} catch ( Exception $e ) {
			WC_Admin_Settings::add_error( $e->getMessage() );
		}
		$most = 'NEMB' === get_woocommerce_currency() ? 8 : 2;
		if ( wc_get_price_decimals() > $most ) {
			/* translators: %d: number of decimals */
			WC_Admin_Settings::add_error( sprintf( __( 'Prices have too many decimals for the checkout server. Use at most %d under WooCommerce, Settings, General.', 'nemb-checkout-woocommerce' ), $most ) );
		}
	}

	public function api() {
		return new Nemb_Checkout_Api( $this->server_url() );
	}

	private function server_url() {
		return Nemb_Checkout_Api::clean_url( $this->get_option( 'server_url' ) );
	}

	public function store_id() {
		return (string) $this->get_option( 'store_id' );
	}

	public function needs_setup() {
		return ! $this->get_option( 'server_url' ) || ! $this->store_id();
	}

	public function is_available() {
		return ! $this->needs_setup() && parent::is_available();
	}

	/**
	 * Two open tabs or a double click must not create two invoices, so the
	 * order stays locked from the first look until the new invoice is saved.
	 */
	public function process_payment( $order_id ) {
		try {
			$redirect = Nemb_Checkout_Orders::locked(
				$order_id,
				function ( WC_Order $order ) {
					return $this->payment_page( $order );
				}
			);
		} catch ( Throwable $e ) {
			Nemb_Checkout_Orders::log( $order_id, $e->getMessage() );
			$notice = __( 'Payment with NEMB is not available right now. You were not charged. Please try again or choose another way to pay.', 'nemb-checkout-woocommerce' );
			if ( current_user_can( 'manage_woocommerce' ) ) {
				/* translators: %s: error message */
				$notice .= ' ' . sprintf( __( 'Only shop managers see this: %s', 'nemb-checkout-woocommerce' ), esc_html( $e->getMessage() ) );
			}
			wc_add_notice( $notice, 'error' );
			return array( 'result' => 'failure' );
		}
		Nemb_Checkout_Orders::remember_customer( $order_id );
		return array(
			'result'   => 'success',
			'redirect' => $redirect,
		);
	}

	/** @return string Where to send the customer: an invoice that is still good, a new one, or the order when nothing is left to pay. */
	private function payment_page( WC_Order $order ) {
		$reuse = '';
		foreach ( array_reverse( Nemb_Checkout_Orders::trusted_invoices( $order ) ) as $record ) {
			$current = $record['server'] === $this->server_url() && $record['store'] === $this->store_id();
			try {
				$invoice = ( new Nemb_Checkout_Api( $record['server'] ) )->get_invoice( $record['id'] );
			} catch ( Exception $e ) {
				Nemb_Checkout_Orders::log( $order->get_id(), $record['id'] . ': ' . $e->getMessage() );
				if ( $current && Nemb_Checkout_Api::MISSING !== $e->getCode() ) {
					throw $e; // It may be paid already. Do not ask for the money again.
				}
				continue;
			}
			Nemb_Checkout_Orders::apply( $order, $invoice, $record );
			if ( $reuse || Nemb_Checkout_Orders::mismatch( $order, $invoice, $record ) ) {
				continue;
			}
			$part = 'paid_partial' === $invoice['exception_status'];
			$open = 'pending' === $invoice['status'] && ( $part || ( $current && isset( $invoice['time_left'] ) && $invoice['time_left'] > 120 ) );
			// A payment already on its way must not be asked for twice.
			if ( $open || in_array( $invoice['status'], array( 'paid', 'unconfirmed', 'confirmed', 'complete' ), true ) ) {
				$reuse = ( new Nemb_Checkout_Api( $record['server'] ) )->checkout_url( $record['id'] );
			}
		}
		if ( $order->is_paid() ) {
			return $this->get_return_url( $order );
		}
		if ( $reuse ) {
			return $reuse;
		}
		if ( $order->has_status( 'on-hold' ) && Nemb_Checkout_Orders::invoices( $order ) ) {
			return $this->get_return_url( $order ); // Part of the money has arrived. The shop decides what happens next.
		}
		return $this->api()->checkout_url( $this->new_invoice( $order ) );
	}

	/** @return string The invoice ID. */
	private function new_invoice( WC_Order $order ) {
		$invoice = $this->api()->create_invoice(
			array(
				'price'            => $order->get_total(),
				'currency'         => $order->get_currency(),
				'store_id'         => $this->store_id(),
				'order_id'         => (string) $order->get_id(),
				'notification_url' => Nemb_Checkout_Orders::notification_url( $order ),
				'redirect_url'     => $this->get_return_url( $order ),
			)
		);
		if ( ! Nemb_Checkout_Api::is_id( $invoice['id'] ) ) {
			throw new Exception( 'The checkout server returned a wrong invoice ID.' );
		}
		$record = array(
			'id'     => $invoice['id'],
			'server' => $this->server_url(),
			'store'  => $this->store_id(),
			'time'   => time(),
		);
		if ( isset( $invoice['price'] ) && is_scalar( $invoice['price'] ) && ! Nemb_Checkout_Orders::same_amount( $invoice['price'], $order->get_total() ) ) {
			throw new Exception( 'The checkout server rounded the total ' . $order->get_total() . ' ' . $order->get_currency() . ' to ' . $invoice['price'] . '. Set fewer decimals under WooCommerce, Settings, General.' );
		}
		$problem = Nemb_Checkout_Orders::mismatch( $order, $invoice, $record );
		if ( $problem ) {
			throw new Exception( $problem );
		}
		if ( empty( $invoice['payments'] ) ) {
			throw new Exception( 'The checkout server offers no way to pay in ' . $order->get_currency() . '. Set a rate rule for the store or use NEMB prices.' );
		}
		$records   = Nemb_Checkout_Orders::invoices( $order );
		$records[] = $record;
		$order->update_meta_data( Nemb_Checkout_Orders::META_INVOICES, $records );
		$order->save();
		/* translators: %s: invoice ID */
		$order->add_order_note( sprintf( __( 'NEMB invoice %s created.', 'nemb-checkout-woocommerce' ), $invoice['id'] ) );
		Nemb_Checkout_Orders::schedule_check( $order->get_id(), 5 * MINUTE_IN_SECONDS );
		return $invoice['id'];
	}
}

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
	}

	public function api() {
		return new Nemb_Checkout_Api( $this->get_option( 'server_url' ) );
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

	public function process_payment( $order_id ) {
		$order = wc_get_order( $order_id );
		try {
			$invoice = $this->reusable_invoice( $order );
			if ( $order->is_paid() ) {
				return array(
					'result'   => 'success',
					'redirect' => $this->get_return_url( $order ),
				);
			}
			if ( ! $invoice ) {
				$invoice = $this->new_invoice( $order );
			}
		} catch ( Exception $e ) {
			Nemb_Checkout_Orders::log( $order_id, $e->getMessage() );
			wc_add_notice( __( 'Payment with NEMB is not available right now. You were not charged. Please try again or choose another way to pay.', 'nemb-checkout-woocommerce' ), 'error' );
			return array( 'result' => 'failure' );
		}
		return array(
			'result'   => 'success',
			'redirect' => $this->api()->checkout_url( $invoice['id'] ),
		);
	}

	/** A customer who comes back gets the same invoice while it is still open and for the same total. */
	private function reusable_invoice( WC_Order &$order ) {
		$ids = Nemb_Checkout_Orders::invoice_ids( $order );
		if ( ! $ids ) {
			return null;
		}
		try {
			Nemb_Checkout_Orders::sync( $order->get_id(), $order->get_order_key() );
		} catch ( Exception $e ) {
			Nemb_Checkout_Orders::log( $order->get_id(), $e->getMessage() );
		}
		$order = wc_get_order( $order->get_id() );
		foreach ( array_reverse( $ids ) as $id ) {
			try {
				$invoice = $this->api()->get_invoice( $id );
			} catch ( Exception $e ) {
				continue; // Deleted on the server. The order can still be paid with a new invoice.
			}
			if ( Nemb_Checkout_Orders::mismatch( $order, $invoice, $this ) ) {
				continue;
			}
			$open = 'pending' === $invoice['status'] && isset( $invoice['time_left'] ) && $invoice['time_left'] > 120;
			// A payment already on its way must not be asked for twice.
			if ( $open || in_array( $invoice['status'], array( 'paid', 'unconfirmed', 'confirmed', 'complete' ), true ) ) {
				return $invoice;
			}
		}
		return null;
	}

	private function new_invoice( WC_Order $order ) {
		$invoice = $this->api()->create_invoice(
			array(
				'price'            => $order->get_total(),
				'currency'         => $order->get_currency(),
				'store_id'         => $this->store_id(),
				'order_id'         => (string) $order->get_id(),
				'buyer_email'      => $order->get_billing_email(),
				'notification_url' => Nemb_Checkout_Orders::notification_url( $order ),
				'redirect_url'     => $this->get_return_url( $order ),
			)
		);
		if ( ! Nemb_Checkout_Api::is_id( $invoice['id'] ) ) {
			throw new Exception( 'The checkout server returned a wrong invoice ID.' );
		}
		$problem = Nemb_Checkout_Orders::mismatch( $order, $invoice, $this );
		if ( $problem ) {
			throw new Exception( $problem );
		}
		if ( empty( $invoice['payments'] ) ) {
			throw new Exception( 'The checkout server offers no way to pay in ' . $order->get_currency() . '. Set a rate rule for the store or use NEMB prices.' );
		}
		$ids   = Nemb_Checkout_Orders::invoice_ids( $order );
		$ids[] = $invoice['id'];
		$order->update_meta_data( Nemb_Checkout_Orders::META_INVOICES, $ids );
		/* translators: %s: invoice ID */
		$order->add_order_note( sprintf( __( 'NEMB invoice %s created.', 'nemb-checkout-woocommerce' ), $invoice['id'] ) );
		$order->save();
		Nemb_Checkout_Orders::schedule_check( $order->get_id() );
		return $invoice;
	}
}

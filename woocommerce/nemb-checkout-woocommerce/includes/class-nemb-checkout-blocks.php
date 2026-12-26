<?php
defined( 'ABSPATH' ) || exit;

use Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType;

/** Shows the payment method in the block checkout, the default in WooCommerce. */
final class Nemb_Checkout_Blocks extends AbstractPaymentMethodType {
	protected $name = Nemb_Checkout_Gateway::ID;

	/** @var Nemb_Checkout_Gateway */
	private $gateway;

	public function initialize() {
		$this->gateway = new Nemb_Checkout_Gateway();
	}

	public function is_active() {
		return $this->gateway->is_available();
	}

	public function get_payment_method_script_handles() {
		wp_register_script(
			'nemb-checkout-blocks',
			plugins_url( 'assets/blocks.js', NEMB_CHECKOUT_FILE ),
			array( 'wc-blocks-registry', 'wc-settings', 'wp-element', 'wp-html-entities' ),
			NEMB_CHECKOUT_VERSION,
			true
		);
		return array( 'nemb-checkout-blocks' );
	}

	public function get_payment_method_data() {
		return array(
			'title'       => $this->gateway->get_title(),
			'description' => $this->gateway->get_description(),
			'button'      => $this->gateway->order_button_text,
			'supports'    => $this->gateway->supports,
		);
	}
}

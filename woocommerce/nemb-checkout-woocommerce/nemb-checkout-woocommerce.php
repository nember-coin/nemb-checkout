<?php
/**
 * Plugin Name: NEMB Checkout for WooCommerce
 * Plugin URI: https://github.com/nember-coin/nemb-checkout
 * Description: Accept Nember (NEMB) through your own NEMB checkout server. Payments go straight to your wallet.
 * Version: 0.1.0
 * Author: Nember developers
 * Author URI: https://nember.org
 * Requires at least: 6.8
 * Requires PHP: 7.4
 * Requires Plugins: woocommerce
 * WC requires at least: 9.0
 * WC tested up to: 11.4
 * Update URI: https://github.com/nember-coin/nemb-checkout
 * License: MIT
 * Text Domain: nemb-checkout-woocommerce
 *
 * Copyright (c) 2026 Nember developers
 */

defined( 'ABSPATH' ) || exit;

define( 'NEMB_CHECKOUT_FILE', __FILE__ );
define( 'NEMB_CHECKOUT_VERSION', '0.1.0' );

register_activation_hook(
	__FILE__,
	function ( $network_wide ) {
		require_once __DIR__ . '/includes/class-nemb-checkout-orders.php';
		Nemb_Checkout_Orders::request_resume( $network_wide );
	}
);

add_action(
	'before_woocommerce_init',
	function () {
		if ( class_exists( \Automattic\WooCommerce\Utilities\FeaturesUtil::class ) ) {
			\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'custom_order_tables', __FILE__, true );
			\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'cart_checkout_blocks', __FILE__, true );
		}
	}
);

add_action(
	'plugins_loaded',
	function () {
		if ( ! class_exists( 'WC_Payment_Gateway' ) ) {
			return;
		}
		require_once __DIR__ . '/includes/class-nemb-checkout-api.php';
		require_once __DIR__ . '/includes/class-nemb-checkout-orders.php';
		require_once __DIR__ . '/includes/class-nemb-checkout-gateway.php';

		add_filter(
			'woocommerce_payment_gateways',
			function ( $gateways ) {
				$gateways[] = 'Nemb_Checkout_Gateway';
				return $gateways;
			}
		);
		Nemb_Checkout_Orders::init();
	}
);

add_action(
	'woocommerce_blocks_payment_method_type_registration',
	function ( $registry ) {
		require_once __DIR__ . '/includes/class-nemb-checkout-blocks.php';
		$registry->register( new Nemb_Checkout_Blocks() );
	}
);

// Lets a shop set its prices in NEMB.
add_filter(
	'woocommerce_currencies',
	function ( $currencies ) {
		$currencies['NEMB'] = 'Nember';
		return $currencies;
	}
);
add_filter(
	'woocommerce_currency_symbol',
	function ( $symbol, $currency ) {
		return 'NEMB' === $currency ? 'NEMB' : $symbol;
	},
	10,
	2
);

add_filter(
	'plugin_action_links_' . plugin_basename( __FILE__ ),
	function ( $links ) {
		$url = admin_url( 'admin.php?page=wc-settings&tab=checkout&section=nemb_checkout' );
		array_unshift( $links, '<a href="' . esc_url( $url ) . '">' . esc_html__( 'Settings', 'nemb-checkout-woocommerce' ) . '</a>' );
		return $links;
	}
);

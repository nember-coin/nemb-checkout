<?php
defined( 'WP_UNINSTALL_PLUGIN' ) || exit;

$nemb_checkout_sites = is_multisite() ? get_sites( array( 'fields' => 'ids', 'number' => 0 ) ) : array( 0 );
foreach ( $nemb_checkout_sites as $nemb_checkout_site ) {
	if ( $nemb_checkout_site ) {
		switch_to_blog( $nemb_checkout_site );
	}
	delete_option( 'woocommerce_nemb_checkout_settings' );
	delete_option( 'nemb_checkout_resume' );
	if ( function_exists( 'as_unschedule_all_actions' ) ) {
		as_unschedule_all_actions( '', array(), 'nemb-checkout' );
	}
	if ( $nemb_checkout_site ) {
		restore_current_blog();
	}
}

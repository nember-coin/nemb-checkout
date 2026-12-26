<?php
if ( ! WC()->session ) { WC()->initialize_session(); }
$GLOBALS['bad'] = 0;
function ok( $what, $good, $more = '' ) { if ( ! $good ) { $GLOBALS['bad']++; } echo ( $good ? '  ok   ' : '  FAIL ' ) . $what . ( $good ? '' : ' ' . ( is_string( $more ) ? $more : json_encode( $more ) ) ) . "\n"; }
function mode( $m = '' ) { file_put_contents( '/state/mode', $m ); }
function ev() { return (string) @file_get_contents( '/state/ev.log' ); }
function ev0() { file_put_contents( '/state/ev.log', '' ); }
function mk( $total = '100', $cur = null, $virtual = false ) {
	$p = new WC_Product_Simple(); $p->set_name( 'x' ); $p->set_regular_price( '100' ); $p->set_virtual( $virtual ); $p->set_downloadable( $virtual ); $p->set_manage_stock( true ); $p->set_stock_quantity( 50 ); $p->save();
	$o = wc_create_order(); $o->add_product( $p, 1, array( 'subtotal' => $total, 'total' => $total ) ); $o->set_payment_method( 'nemb_checkout' ); $o->set_billing_email( 'b@example.com' ); $o->set_created_via( 'checkout' );
	if ( $cur ) { $o->set_currency( $cur ); }
	$o->calculate_totals(); $o->save(); return $o->get_id();
}
function fresh( $id ) { wp_cache_flush(); return wc_get_order( $id ); }
function pay( $id ) { wp_cache_flush(); wc_clear_notices(); $r = ( new Nemb_Checkout_Gateway() )->process_payment( $id ); return $r['result'] . ' ' . ( $r['redirect'] ?? wp_strip_all_tags( implode( ' ', array_column( wc_get_notices( 'error' ), 'notice' ) ) ) ); }
function ids( $id ) { return array_column( Nemb_Checkout_Orders::invoices( fresh( $id ) ), 'id' ); }
function setinv( $i, $k ) { $s = ps_state(); $s[ $i ] = array_merge( $s[ $i ], $k ); ps_save( $s ); }
function sy( $id ) { wp_cache_flush(); try { return Nemb_Checkout_Orders::sync( $id ); } catch ( Throwable $e ) { return 'EXC ' . $e->getMessage(); } }
function st( $id ) { return fresh( $id )->get_status(); }
function paidby( $id ) { return fresh( $id )->get_meta( '_nemb_checkout_paid_invoice' ); }
function notes( $id ) { return implode( "\n", array_map( function ( $n ) { return $n->content; }, wc_get_order_notes( array( 'order_id' => $id ) ) ) ); }
function planned( $id ) { return as_get_scheduled_actions( array( 'hook' => 'nemb_checkout_check_order', 'args' => array( $id ), 'status' => 'pending' ) ); }
function setting( $k ) { $s = get_option( 'woocommerce_nemb_checkout_settings' ); update_option( 'woocommerce_nemb_checkout_settings', array_merge( $s, $k ) ); }

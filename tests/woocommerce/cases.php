<?php require __DIR__ . '/lib.php';
mode(); ev0();
echo 'HPOS ' . get_option( 'woocommerce_custom_orders_table_enabled' ) . "\n";
echo "normal payment\n";
$o = mk(); $r = pay( $o ); $i = ids( $o )[0];
ok( 'sent to the invoice', "success https://pay.test/i/$i" === $r, $r );
ok( 'one check planned', 1 === count( planned( $o ) ) );
ok( 'same invoice again', pay( $o ) === $r && 1 === count( ids( $o ) ) );
$b = ps_state()[ $i ];
ok( 'no email or order key in the notification address', ! isset( $b['buyer_email'] ) && false === strpos( $b['notification_url'], fresh( $o )->get_order_key() ), $b );
setinv( $i, array( 'status' => 'paid', 'tx_hashes' => array( 'aa' ) ) ); ok( 'seen is not settled', false === sy( $o ) ); ok( 'on hold', 'on-hold' === st( $o ) );
ok( 'paying again shows the same invoice', pay( $o ) === $r );
setinv( $i, array( 'status' => 'complete' ) ); ev0(); ok( 'settled', true === sy( $o ) ); sy( $o );
ok( 'processing, once', 'processing' === st( $o ) && 1 === substr_count( ev(), 'payment_complete' ) && paidby( $o ) === $i && 'aa' === fresh( $o )->get_transaction_id(), ev() );
ok( 'paid order goes to the thank you page', false !== strpos( pay( $o ), 'key=wc_order' ) );
$o = mk( '100', null, true ); pay( $o ); setinv( ids( $o )[0], array( 'status' => 'complete' ) ); sy( $o ); ok( 'virtual order is completed', 'completed' === st( $o ) );

echo "unpaid, expired\n";
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'expired', 'time_left' => 0 ) );
ok( 'settled, still pending', true === sy( $o ) && 'pending' === st( $o ) ); pay( $o ); ok( 'new invoice', 2 === count( ids( $o ) ) && 1 === count( planned( $o ) ) );
setinv( ids( $o )[1], array( 'time_left' => 60 ) ); pay( $o ); ok( 'two minutes left: new invoice', 3 === count( ids( $o ) ) );
setinv( $i, array( 'status' => 'complete' ) ); sy( $o ); ok( 'late payment of the first counts', 'processing' === st( $o ) && paidby( $o ) === $i );
setinv( ids( $o )[2], array( 'status' => 'complete' ) ); sy( $o ); sy( $o ); ok( 'second payment is reported once', 1 === substr_count( notes( $o ), 'second payment' ), notes( $o ) );

echo "marked as paid by hand\n";
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'paid' ) ); sy( $o ); fresh( $o )->update_status( 'processing' ); setinv( $i, array( 'status' => 'complete' ) ); sy( $o ); sy( $o );
ok( 'no advice to return the only payment', false === strpos( notes( $o ), 'Consider returning' ) && 1 === substr_count( notes( $o ), 'already marked as paid' ) && paidby( $o ) === $i, notes( $o ) );
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'complete' ) ); $x = fresh( $o ); $f = new WC_Order_Item_Fee(); $f->set_total( 5 ); $x->add_item( $f ); $x->calculate_totals();
sy( $o ); ok( 'changed total: on hold', 'on-hold' === st( $o ) && false !== strpos( notes( $o ), 'not the order total' ) ); fresh( $o )->update_status( 'processing' ); sy( $o );
ok( 'accepted by the shop: no advice to return', false === strpos( notes( $o ), 'Consider returning' ) && paidby( $o ) === $i );

echo "server trouble while the customer pays again\n";
foreach ( array( 'timeout', '500', 'html', 'proxy404', 'route404' ) as $m ) { $o = mk(); pay( $o ); setinv( ids( $o )[0], array( 'status' => 'paid' ) ); mode( $m ); $r = pay( $o ); mode(); ok( "$m: no second invoice", 0 === strpos( $r, 'failure' ) && 1 === count( ids( $o ) ), $r ); }
$o = mk(); pay( $o ); $s = ps_state(); unset( $s[ ids( $o )[0] ] ); ps_save( $s ); ok( 'deleted on the server: new invoice', 0 === strpos( pay( $o ), 'success' ) && 2 === count( ids( $o ) ) ); ok( 'deleted one does not block', false === sy( $o ) );
$o = mk(); pay( $o ); setinv( ids( $o )[0], array( 'status' => 'expired' ) ); pay( $o ); mode( 'timeout' ); ev0(); $r = sy( $o ); mode(); ok( 'dead server is asked once, for 5 s', 1 === substr_count( ev(), 'GET pay 5' ), ev() . $r );

echo "part payment\n";
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'exception_status' => 'paid_partial', 'sent_amount' => '60', 'time_left' => 30 ) ); ok( 'back to the same invoice', false !== strpos( pay( $o ), $i ) );
setinv( $i, array( 'status' => 'expired' ) ); $r = pay( $o ); ok( 'expired: on hold, no new invoice', 'on-hold' === st( $o ) && 1 === count( ids( $o ) ) && false !== strpos( notes( $o ), '60' ), $r );
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'time_left' => 60 ) ); pay( $o ); setinv( $i, array( 'exception_status' => 'paid_partial', 'sent_amount' => '60' ) ); setinv( ids( $o )[1], array( 'status' => 'complete' ) ); sy( $o ); setinv( $i, array( 'status' => 'expired' ) ); sy( $o );
ok( 'part payment beside a full one is reported', 'processing' === st( $o ) && false !== strpos( notes( $o ), '60' ), notes( $o ) );

echo "amounts\n";
foreach ( array( array( '100.5', 'JPY', false ), array( '100', 'JPY', true ), array( '10.12', 'EUR', true ) ) as $t ) { $o = mk( $t[0], $t[1] ); $r = pay( $o ); ok( "$t[0] $t[1]", $t[2] === ( 0 === strpos( $r, 'success' ) ), $r ); }
update_option( 'woocommerce_price_num_decimals', 3 ); wp_set_current_user( 1 ); $r = pay( mk( '10.125', 'EUR' ) ); wp_set_current_user( 0 ); ok( 'manager sees the reason', false !== strpos( $r, 'fewer decimals' ), $r );
update_option( 'woocommerce_price_num_decimals', 8 ); ok( '8 decimals of NEMB', 0 === strpos( pay( mk( '1234567.12345678', 'NEMB' ) ), 'success' ) ); update_option( 'woocommerce_price_num_decimals', 2 );
$o = mk(); pay( $o ); setinv( ids( $o )[0], array( 'status' => 'complete', 'exception_status' => 'paid_over', 'sent_amount' => '500', 'payment_id' => 'M1', 'payments' => array( array( 'id' => 'M1', 'required_confirmations' => 0 ) ) ) ); sy( $o );
ok( 'paid too much, and without confirmations: both noted', 'processing' === st( $o ) && false !== strpos( notes( $o ), '500' ) && false !== strpos( notes( $o ), 'without waiting' ), notes( $o ) );

echo "crash and retry\n";
foreach ( array( 'woocommerce_pre_payment_complete', 'woocommerce_order_status_processing', 'woocommerce_payment_complete' ) as $hook ) {
	$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'complete' ) );
	$boom = function () { throw new Error( 'other plugin' ); }; add_action( $hook, $boom, 1 ); $r = sy( $o ); remove_action( $hook, $boom, 1 );
	sy( $o ); ok( "$hook: paid after the next check", 'processing' === st( $o ) && paidby( $o ) === $i && false === strpos( notes( $o ), 'Consider' ), st( $o ) . $r . notes( $o ) );
}
$o = mk(); pay( $o ); setinv( ids( $o )[0], array( 'status' => 'complete' ) ); add_action( 'woocommerce_pre_payment_complete', $boom ); Nemb_Checkout_Orders::handle_scheduled_check( $o ); remove_action( 'woocommerce_pre_payment_complete', $boom ); ok( 'a crash keeps the next check', 1 === count( planned( $o ) ) && 'pending' === st( $o ) );
Nemb_Checkout_Orders::handle_scheduled_check( $o ); ok( 'which finishes the order and stops', 0 === count( planned( $o ) ) && 'processing' === st( $o ) );

echo "settings changed with open orders\n";
$o = mk(); pay( $o ); $i = ids( $o )[0]; setting( array( 'store_id' => 'OTHERSTORE1', 'server_url' => 'https://old.test' ) ); setinv( $i, array( 'status' => 'complete' ) ); sy( $o ); ok( 'old invoice still counts', 'processing' === st( $o ), notes( $o ) );
$o = mk(); pay( $o ); setting( array( 'store_id' => 'STORE12345', 'server_url' => 'https://pay.test' ) ); pay( $o ); ok( 'open order gets an invoice from the new store', 2 === count( ids( $o ) ) );

$old = function ( $days ) { $o = mk(); setting( array( 'server_url' => 'https://old.test' ) ); pay( $o ); setting( array( 'server_url' => 'https://pay.test' ) ); $x = fresh( $o ); $rec = Nemb_Checkout_Orders::invoices( $x ); $rec[0]['time'] -= $days * 86400; $x->update_meta_data( '_nemb_checkout_invoices', $rec ); $x->save(); setinv( $rec[0]['id'], array( 'status' => 'complete' ) ); ev0(); return $o; };
$o = $old( 13 ); sy( $o ); ok( 'previous server is believed for 14 days', 'processing' === st( $o ) );
$o = $old( 15 ); $r = sy( $o ); ok( 'but not longer', true === $r && 'pending' === st( $o ) && '' === ev(), ev() ); pay( $o ); ok( 'also not when paying again', false === strpos( ev(), 'old' ) && 'pending' === st( $o ), ev() );
$o = $old( 0 ); setting( array( 'old_servers' => 'no' ) ); sy( $o ); pay( $o ); setting( array( 'old_servers' => 'yes' ) ); ok( 'or not at all when turned off', 'pending' === st( $o ) && false === strpos( ev(), 'old' ), ev() );

echo "strangers\n";
$stock = function ( $o ) { $i = fresh( $o )->get_items(); return (int) wc_get_product( reset( $i )->get_product_id() )->get_stock_quantity(); };
foreach ( array( 'pending', 'cancelled' ) as $s ) { $o = mk(); pay( $o ); if ( 'pending' !== $s ) { fresh( $o )->update_status( $s ); } setinv( ids( $o )[0], array( 'status' => 'expired', 'exception_status' => 'paid_partial', 'sent_amount' => '0.00000001' ) ); sy( $o ); ok( "$s, tiny payment: on hold, stock untouched", 'on-hold' === st( $o ) && 50 === $stock( $o ), st( $o ) . $stock( $o ) ); }
fresh( $o )->update_status( 'processing' ); ok( 'accepted by the shop: stock goes down', 49 === $stock( $o ) );
$o = mk(); pay( $o ); setinv( ids( $o )[0], array( 'status' => 'paid' ) ); sy( $o ); ok( 'full payment seen: stock goes down', 49 === $stock( $o ) );
$grace = function ( $o ) { return apply_filters( 'woocommerce_order_email_verification_grace_period', 600, fresh( $o ), 'order-received' ); };
ok( 'order key alone does not show the address', 600 === $grace( $o ) && 600 === $grace( mk() ) && null === WC()->session->set( 'nemb_checkout_orders', array() ) && 0 === $grace( $o ) );
$call = function ( $o ) { return json_decode( wp_remote_retrieve_body( wp_remote_get( Nemb_Checkout_Orders::notification_url( fresh( $o ) ), array( 'timeout' => 60 ) ) ), true ); };
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'complete' ) ); $r = $call( $o ); ok( 'notification over HTTP pays the order', array( 'ok' => true ) === $r && 'processing' === st( $o ), $r );
as_unschedule_all_actions( 'nemb_checkout_check_order', array( $o ) ); ev0(); for ( $n = 0; $n < 5; $n++ ) { $r = $call( $o ); } $p = planned( $o );
ok( 'repeated for a paid order: one planned check, no request', array( 'ok' => true ) === $r && 1 === count( $p ) && '' === ev(), array( $r, count( $p ), ev() ) );
$key = key( $p ); $call( $o ); ok( 'and it stays where it is', $key === key( planned( $o ) ) );
$o = mk(); pay( $o ); $t = microtime( true ); Nemb_Checkout_Orders::locked( $o, function () use ( $call, $o, &$r ) { ev0(); $r = $call( $o ); } ); $p = planned( $o );
ok( 'order busy: answered at once, checked soon', array( 'ok' => true ) === $r && microtime( true ) - $t < 8 && '' === ev() && 1 === count( $p ) && reset( $p )->get_schedule()->get_date()->getTimestamp() < time() + 60, array( $r, microtime( true ) - $t, ev() ) );

echo "odd states\n";
$o = mk(); pay( $o ); $i = ids( $o )[0]; fresh( $o )->update_status( 'cancelled' ); setinv( $i, array( 'status' => 'complete' ) ); sy( $o ); ok( 'cancelled, then paid', 'processing' === st( $o ) );
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'complete', 'order_id' => '1' ) ); sy( $o ); ok( 'invoice of another order', 'on-hold' === st( $o ) && '' === paidby( $o ) );
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'complete', 'currency' => array( 'x' ), 'tx_hashes' => array( array() ) ) ); $r = sy( $o ); ok( 'strange answer is not a payment', 'on-hold' === st( $o ), $r );
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'invalid', 'exception_status' => 'failed_confirm', 'sent_amount' => '100' ) ); sy( $o ); ok( 'not confirmed in time: on hold', 'on-hold' === st( $o ) ); setinv( $i, array( 'status' => 'complete' ) ); sy( $o ); ok( 'marked complete on the server later', 'processing' === st( $o ) );
$o = mk(); pay( $o ); $i = ids( $o )[0]; setinv( $i, array( 'status' => 'complete' ) ); sy( $o ); fresh( $o )->update_status( 'refunded' ); sy( $o ); ok( 'refunded order stays refunded', 'refunded' === st( $o ) );

echo "checks over time\n";
$o = mk(); pay( $o ); $n = 0; $x = fresh( $o ); $rec = Nemb_Checkout_Orders::invoices( $x ); $at = 0; $before24 = 0;
while ( $n < 200 ) { $p = planned( $o ); if ( ! $p ) { break; } $n++; $due = reset( $p )->get_schedule()->get_date()->getTimestamp() - time(); $at += $due; $before24 += $at < 26 * 3600 ? 1 : 0; $x = fresh( $o ); $rec[0]['time'] = time() - $at; $x->update_meta_data( '_nemb_checkout_invoices', $rec ); $x->save(); as_unschedule_all_actions( 'nemb_checkout_check_order', array( $o ) ); mode( 'timeout' ); Nemb_Checkout_Orders::handle_scheduled_check( $o ); mode(); }
ok( "an unreachable server is asked $n times in " . round( $at / 86400, 1 ) . ' days', $at > 13 * 86400 && $n < 100 && $before24 > 15 );
$o = mk(); pay( $o ); as_unschedule_all_actions( 'nemb_checkout_check_order' ); update_option( 'nemb_checkout_resume', 1 ); Nemb_Checkout_Orders::resume_checks(); ok( 'activation plans lost checks', 1 === count( planned( $o ) ) && ! get_option( 'nemb_checkout_resume' ) );
$x = mk(); as_unschedule_all_actions( 'nemb_checkout_check_order' ); update_option( 'nemb_checkout_resume', 1 ); Nemb_Checkout_Orders::resume_checks(); ok( 'but not for orders without an invoice', 0 === count( planned( $x ) ) );
ok( 'order action', isset( apply_filters( 'woocommerce_order_actions', array(), fresh( $o ) )['nemb_checkout_check'] ) && ! isset( apply_filters( 'woocommerce_order_actions', array(), fresh( $x ) )['nemb_checkout_check'] ) );
foreach ( array( 'https://x.y/api/', 'https://x.y/admin', 'https://x.y//api/admin', 'https://x.y/?a=1', ' https://x.y/#z ' ) as $u ) { ok( "address $u", 'https://x.y' === Nemb_Checkout_Api::clean_url( $u ), Nemb_Checkout_Api::clean_url( $u ) ); }
echo $GLOBALS['bad'] ? "FAILED {$GLOBALS['bad']}\n" : "ALL OK\n";

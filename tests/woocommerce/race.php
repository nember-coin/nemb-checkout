<?php require __DIR__ . '/lib.php';
// Usage: race.php mk <paid 0|1> <mode> | pay | hook | cron | admin | show <name>
$meet = function () { file_put_contents( '/state/b.' . getmypid(), '' ); $t = microtime( true ); while ( count( glob( '/state/b.*' ) ) < (int) file_get_contents( '/state/n' ) && microtime( true ) - $t < 30 ) { usleep( 10000 ); } };
$id = (int) @file_get_contents( '/state/oid' );
switch ( $args[0] ) {
	case 'mk':
		mode(); array_map( 'unlink', glob( '/state/b.*' ) ); $o = mk(); if ( $args[1] ) { pay( $o ); setinv( ids( $o )[0], array( 'status' => 'complete' ) ); }
		file_put_contents( '/state/oid', $o ); file_put_contents( '/state/n', $args[3] ); ev0(); mode( $args[2] ); break;
	case 'pay': wc_get_order( $id ); $meet(); echo ( new Nemb_Checkout_Gateway() )->process_payment( $id )['redirect'] ?? 'refused', "\n"; break;
	case 'hook': wc_get_order( $id ); $meet(); Nemb_Checkout_Orders::sync( $id ); break;
	case 'cron': wc_get_order( $id ); $meet(); Nemb_Checkout_Orders::handle_scheduled_check( $id ); break;
	case 'show':
		mode(); $n = notes( $id ); $s = array_filter( ps_state(), function ( $x ) use ( $id ) { return (string) $id === (string) $x['order_id']; } );
		ok( "$args[1]: every invoice on the server is known to the order", count( $s ) === count( ids( $id ) ) && 1 === count( $s ), array( count( $s ), ids( $id ) ) );
		if ( 'paid' === $args[1] ) { ok( 'paid: handled once', 1 === substr_count( ev(), 'payment_complete' ) && 1 === substr_count( ev(), 'stock' ) && 'processing' === st( $id ) && false === strpos( $n, 'Consider' ), ev() . $n ); }
}

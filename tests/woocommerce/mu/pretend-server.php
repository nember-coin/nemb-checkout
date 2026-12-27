<?php
// Test only: answers for the checkout server from /state/inv.json, with faults from /state/mode.
function ps_state() { return json_decode( @file_get_contents( '/state/inv.json' ) ?: '{}', true ) ?: array(); }
function ps_save( $s ) { file_put_contents( '/state/inv.json', json_encode( $s ), LOCK_EX ); }
function ps_log( $l ) { file_put_contents( '/state/ev.log', $l . "\n", FILE_APPEND ); }
add_filter( 'pre_http_request', function ( $r, $a, $u ) {
	if ( 0 === strpos( $u, 'http://localhost/' ) ) {
		return $r; // The shop itself.
	}
	if ( ! preg_match( '~^https://(pay|old)\.test/api(/.*)$~', $u, $m ) ) {
		return new WP_Error( 'blocked', 'blocked' );
	}
	$mode   = trim( @file_get_contents( '/state/mode' ) ?: '' );
	$answer = function ( $body, $code = 200 ) {
		return array( 'headers' => array(), 'body' => is_string( $body ) ? $body : json_encode( $body ), 'response' => array( 'code' => $code, 'message' => '' ), 'cookies' => array() );
	};
	ps_log( $a['method'] . ' ' . $m[1] . ' ' . $a['timeout'] );
	if ( 'POST' === $a['method'] ) {
		if ( 'slowpost' === $mode ) { sleep( 2 ); }
		$b  = json_decode( $a['body'], true );
		$id = 'INV' . strtoupper( bin2hex( random_bytes( 6 ) ) );
		$d  = array( 'JPY' => 0, 'NEMB' => 8, 'KWD' => 3 )[ $b['currency'] ] ?? 2;
		$s  = ps_state();
		$s[ $id ] = array( 'id' => $id, 'price' => number_format( round( (float) $b['price'], $d ), $d, '.', '' ), 'status' => 'pending', 'exception_status' => 'none', 'time_left' => 900, 'tx_hashes' => array(), 'sent_amount' => '0', 'payment_id' => null, 'payments' => array( array( 'id' => 'M1', 'required_confirmations' => 6 ) ) ) + $b;
		ps_save( $s );
		return $answer( $s[ $id ] );
	}
	switch ( $mode ) {
		case 'timeout': return new WP_Error( 'http_request_failed', 'cURL error 28: timed out' );
		case '500': return $answer( 'Internal Server Error', 500 );
		case 'html': return $answer( '<html>login</html>' );
		case 'proxy404': return $answer( '<html>404</html>', 404 );
		case 'route404': return $answer( array( 'detail' => 'Not Found' ), 404 );
		case 'slowget': sleep( 2 );
	}
	$s = ps_state(); $id = basename( $m[2] );
	return isset( $s[ $id ] ) ? $answer( $s[ $id ] ) : $answer( array( 'error' => 'Not found', 'detail' => "Object with id $id does not exist" ), 404 );
}, 10, 3 );
add_action( 'woocommerce_payment_complete', function ( $id ) { ps_log( "payment_complete $id" ); } );
add_action( 'woocommerce_reduce_order_stock', function ( $o ) { ps_log( 'stock ' . $o->get_id() ); } );
add_filter( 'pre_wp_mail', function ( $x, $a ) { ps_log( 'mail ' . $a['subject'] ); return true; }, 10, 2 );

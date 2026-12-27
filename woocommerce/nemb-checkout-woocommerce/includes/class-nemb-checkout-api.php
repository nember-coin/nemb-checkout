<?php
defined( 'ABSPATH' ) || exit;

/** Talks to the shop owner's checkout server. */
class Nemb_Checkout_Api {
	/** Exception codes: the server says that the invoice does not exist, or it cannot be reached at all. */
	const MISSING     = 404;
	const UNREACHABLE = 1;

	/** @var string */
	private $url;

	public function __construct( $url ) {
		$this->url = self::clean_url( $url );
	}

	/** Accepts the address with or without /, /api or /admin at the end. */
	public static function clean_url( $url ) {
		$url = preg_replace( '~[?#].*$~s', '', trim( (string) $url ) );
		return preg_replace( '~(/+(api|admin))*/*$~i', '', $url );
	}

	/** Payment data must not travel unencrypted. Plain HTTP is only allowed on the same machine. */
	public static function is_allowed_url( $url ) {
		$parts = wp_parse_url( $url );
		if ( empty( $parts['host'] ) || empty( $parts['scheme'] ) || isset( $parts['user'] ) ) {
			return false;
		}
		return 'https' === $parts['scheme'] || ( 'http' === $parts['scheme'] && in_array( $parts['host'], array( 'localhost', '127.0.0.1' ), true ) );
	}

	public static function is_id( $id ) {
		return is_string( $id ) && 1 === preg_match( '/^[A-Za-z0-9]{8,64}$/D', $id );
	}

	public function checkout_url( $id ) {
		return $this->url . '/i/' . $id;
	}

	public function create_invoice( array $fields ) {
		return $this->request( 'POST', '/invoices', $fields, 'id', 20 );
	}

	public function get_invoice( $id ) {
		$invoice = $this->request( 'GET', '/invoices/' . $id );
		if ( $invoice['id'] !== $id ) {
			throw new Exception( 'The checkout server returned another invoice.' );
		}
		// Everything below is compared or shown as text.
		foreach ( array( 'status', 'exception_status', 'store_id', 'order_id', 'price', 'currency', 'sent_amount' ) as $field ) {
			$invoice[ $field ] = isset( $invoice[ $field ] ) && is_scalar( $invoice[ $field ] ) ? (string) $invoice[ $field ] : '';
		}
		return $invoice;
	}

	public function get_coins() {
		return (array) $this->request( 'GET', '/cryptos', null, 'result' )['result'];
	}

	private function request( $method, $path, $body = null, $required = 'id', $timeout = 5 ) {
		if ( ! self::is_allowed_url( $this->url ) ) {
			throw new Exception( 'The checkout server address must start with https://.' );
		}
		$args = array(
			'method'      => $method,
			'timeout'     => $timeout,
			'redirection' => 0,
			'limit_response_size' => MB_IN_BYTES,
			'headers'     => array(
				'Accept'       => 'application/json',
				'Content-Type' => 'application/json',
			),
		);
		if ( null !== $body ) {
			$args['body'] = wp_json_encode( $body );
		}
		$response = wp_remote_request( $this->url . '/api' . $path, $args );
		if ( is_wp_error( $response ) ) {
			throw new Exception( 'No answer from the checkout server: ' . $response->get_error_message(), self::UNREACHABLE );
		}
		$code = (int) wp_remote_retrieve_response_code( $response );
		$data = json_decode( wp_remote_retrieve_body( $response ), true );
		// A proxy or a wrong address can answer 404 too, but not with this text.
		if ( 404 === $code && is_array( $data ) && isset( $data['detail'] ) && is_string( $data['detail'] ) && false !== strpos( $data['detail'], 'does not exist' ) ) {
			throw new Exception( 'The invoice does not exist on the checkout server.', self::MISSING );
		}
		if ( 200 !== $code || ! is_array( $data ) || ! isset( $data[ $required ] ) ) {
			throw new Exception( 'Unexpected answer from the checkout server (HTTP ' . $code . ').' );
		}
		return $data;
	}
}

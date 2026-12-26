<?php
defined( 'ABSPATH' ) || exit;

/** Talks to the shop owner's checkout server. */
class Nemb_Checkout_Api {
	/** @var string */
	private $url;

	public function __construct( $url ) {
		$this->url = self::clean_url( $url );
	}

	/** Accepts the address with or without /, /api or /admin at the end. */
	public static function clean_url( $url ) {
		return preg_replace( '~(/(api|admin))?/*$~i', '', trim( (string) $url ) );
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
		return is_string( $id ) && 1 === preg_match( '/^[A-Za-z0-9]{8,64}$/', $id );
	}

	public function checkout_url( $id ) {
		return $this->url . '/i/' . $id;
	}

	public function create_invoice( array $fields ) {
		return $this->request( 'POST', '/invoices', $fields );
	}

	public function get_invoice( $id ) {
		$invoice = $this->request( 'GET', '/invoices/' . $id );
		if ( $invoice['id'] !== $id ) {
			throw new Exception( 'The checkout server returned another invoice.' );
		}
		return $invoice;
	}

	public function get_coins() {
		return (array) $this->request( 'GET', '/cryptos', null, 'result' )['result'];
	}

	private function request( $method, $path, $body = null, $required = 'id' ) {
		if ( ! self::is_allowed_url( $this->url ) ) {
			throw new Exception( 'The checkout server address must start with https://.' );
		}
		$args = array(
			'method'      => $method,
			'timeout'     => 20,
			'redirection' => 0,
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
			throw new Exception( 'No answer from the checkout server: ' . $response->get_error_message() );
		}
		$code = (int) wp_remote_retrieve_response_code( $response );
		$data = json_decode( wp_remote_retrieve_body( $response ), true );
		if ( 200 !== $code || ! is_array( $data ) || ! isset( $data[ $required ] ) ) {
			throw new Exception( 'Unexpected answer from the checkout server (HTTP ' . $code . ').' );
		}
		return $data;
	}
}

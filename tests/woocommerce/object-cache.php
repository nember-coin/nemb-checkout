<?php
// Test only: a persistent object cache in files, to act like a shop with Redis.
class WP_Object_Cache {
	private $mem = array(); private $np = array(); private $blog = '';
	private function f( $k, $g ) { return '/state/oc/' . md5( $this->blog . "|$g|$k" ); }
	public function get( $k, $g = 'default', $force = false, &$found = null ) {
		$g = $g ?: 'default'; $m = "$g|$k"; $found = true;
		if ( ! $force && array_key_exists( $m, $this->mem ) ) { return is_object( $this->mem[ $m ] ) ? clone $this->mem[ $m ] : $this->mem[ $m ]; }
		if ( empty( $this->np[ $g ] ) && false !== ( $d = @file_get_contents( $this->f( $k, $g ) ) ) && ( $d = @unserialize( $d ) ) && ( ! $d[0] || $d[0] > time() ) ) { return $this->mem[ $m ] = $d[1]; }
		$found = false; return false;
	}
	public function set( $k, $v, $g = 'default', $e = 0 ) {
		$g = $g ?: 'default'; $this->mem[ "$g|$k" ] = is_object( $v ) ? clone $v : $v;
		if ( empty( $this->np[ $g ] ) ) { @mkdir( '/state/oc' ); $t = '/state/oc/t' . getmypid(); file_put_contents( $t, serialize( array( $e ? time() + (int) $e : 0, $v ) ) ); rename( $t, $this->f( $k, $g ) ); }
		return true;
	}
	public function add( $k, $v, $g = 'default', $e = 0 ) { $this->get( $k, $g, false, $f ); return $f ? false : $this->set( $k, $v, $g, $e ); }
	public function replace( $k, $v, $g = 'default', $e = 0 ) { $this->get( $k, $g, false, $f ); return $f ? $this->set( $k, $v, $g, $e ) : false; }
	public function delete( $k, $g = 'default' ) { $g = $g ?: 'default'; unset( $this->mem[ "$g|$k" ] ); @unlink( $this->f( $k, $g ) ); return true; }
	public function incr( $k, $n, $g ) { $v = $this->get( $k, $g, true, $f ); if ( ! $f ) { return false; } $v = max( 0, (int) $v + $n ); $this->set( $k, $v, $g ); return $v; }
	public function flush() { $this->mem = array(); array_map( 'unlink', glob( '/state/oc/*' ) ?: array() ); return true; }
	public function flush_mem() { $this->mem = array(); return true; }
	public function np( $g ) { foreach ( (array) $g as $x ) { $this->np[ $x ] = 1; } }
	public function blog( $b ) { $this->blog = $b; }
}
function wp_cache_init() { $GLOBALS['wp_object_cache'] = new WP_Object_Cache(); }
function wp_cache_get( $k, $g = '', $force = false, &$found = null ) { return $GLOBALS['wp_object_cache']->get( $k, $g, $force, $found ); }
function wp_cache_set( $k, $v, $g = '', $e = 0 ) { return $GLOBALS['wp_object_cache']->set( $k, $v, $g, $e ); }
function wp_cache_add( $k, $v, $g = '', $e = 0 ) { return $GLOBALS['wp_object_cache']->add( $k, $v, $g, $e ); }
function wp_cache_replace( $k, $v, $g = '', $e = 0 ) { return $GLOBALS['wp_object_cache']->replace( $k, $v, $g, $e ); }
function wp_cache_delete( $k, $g = '' ) { return $GLOBALS['wp_object_cache']->delete( $k, $g ); }
function wp_cache_incr( $k, $n = 1, $g = '' ) { return $GLOBALS['wp_object_cache']->incr( $k, $n, $g ); }
function wp_cache_decr( $k, $n = 1, $g = '' ) { return $GLOBALS['wp_object_cache']->incr( $k, -$n, $g ); }
function wp_cache_flush() { return $GLOBALS['wp_object_cache']->flush(); }
function wp_cache_flush_runtime() { return $GLOBALS['wp_object_cache']->flush_mem(); }
function wp_cache_close() { return true; }
function wp_cache_add_global_groups( $g ) {}
function wp_cache_add_non_persistent_groups( $g ) { $GLOBALS['wp_object_cache']->np( $g ); }
function wp_cache_switch_to_blog( $b ) { $GLOBALS['wp_object_cache']->blog( $b ); }
function wp_cache_supports( $f ) { return 'flush_runtime' === $f; }

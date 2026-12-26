( function () {
	const { registerPaymentMethod } = window.wc.wcBlocksRegistry;
	const { createElement } = window.wp.element;
	const { decodeEntities } = window.wp.htmlEntities;
	const settings = window.wc.wcSettings.getSetting( 'nemb_checkout_data', {} );
	const title = decodeEntities( settings.title || 'Nember (NEMB)' );
	const content = createElement( 'div', null, decodeEntities( settings.description || '' ) );

	registerPaymentMethod( {
		name: 'nemb_checkout',
		label: createElement( 'span', null, title ),
		ariaLabel: title,
		content,
		edit: content,
		placeOrderButtonLabel: settings.button,
		canMakePayment: () => true,
		supports: { features: settings.supports || [ 'products' ] },
	} );
} )();

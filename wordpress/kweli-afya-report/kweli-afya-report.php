<?php
/**
 * Plugin Name: Kweli Afya Report Form
 * Description: Embeds the Kweli Afya health report form. Add [kweli_afya_report] to any page or post. Set the form address under Settings › Kweli Afya.
 * Version:     0.1.0
 * Author:      Willow Health Media
 * License:     GPL-2.0-or-later
 * Text Domain: kweli-afya-report
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

const KWELI_AFYA_OPTION = 'kweli_afya_form_url';

/**
 * Shortcode: [kweli_afya_report lang="sw" title="Report a health concern"]
 * Attributes:
 *   lang   en (default) or sw
 *   src    form address, overriding the one in Settings
 *   title  accessible name of the frame
 */
function kweli_afya_report_shortcode( $atts ) {
	$a = shortcode_atts(
		array(
			'src'   => get_option( KWELI_AFYA_OPTION, '' ),
			'lang'  => 'en',
			'title' => __( 'Kweli Afya health report form', 'kweli-afya-report' ),
		),
		$atts,
		'kweli_afya_report'
	);

	$src = esc_url_raw( $a['src'] );
	if ( empty( $src ) ) {
		return current_user_can( 'manage_options' )
			? '<p><strong>Kweli Afya:</strong> ' . esc_html__( 'set the form address under Settings › Kweli Afya.', 'kweli-afya-report' ) . '</p>'
			: '';
	}

	$parts  = wp_parse_url( $src );
	$origin = $parts['scheme'] . '://' . $parts['host'] . ( isset( $parts['port'] ) ? ':' . $parts['port'] : '' );
	$lang   = in_array( $a['lang'], array( 'en', 'sw' ), true ) ? $a['lang'] : 'en';
	$src    = add_query_arg( array( 'lang' => $lang, 'embed' => '1' ), $src );
	$id     = 'kweli-afya-' . wp_unique_id();

	ob_start();
	?>
	<iframe
		id="<?php echo esc_attr( $id ); ?>"
		src="<?php echo esc_url( $src ); ?>"
		title="<?php echo esc_attr( $a['title'] ); ?>"
		style="display:block;width:100%;max-width:760px;min-height:900px;border:0;margin:0 auto;"
		loading="lazy"
		referrerpolicy="strict-origin-when-cross-origin"></iframe>
	<script>
	(function () {
		var frame = document.getElementById(<?php echo wp_json_encode( $id ); ?>);
		var origin = <?php echo wp_json_encode( $origin ); ?>;
		window.addEventListener('message', function (e) {
			if (!frame || e.origin !== origin || e.source !== frame.contentWindow) return;
			var d = e.data || {};
			if (d.type === 'kweli-afya:height' && typeof d.height === 'number') {
				frame.style.minHeight = '0';
				frame.style.height = Math.min(Math.max(d.height, 300), 6000) + 'px';
			} else if (d.type === 'kweli-afya:scroll-top') {
				frame.scrollIntoView({ behavior: 'smooth', block: 'start' });
			}
		});
	})();
	</script>
	<?php
	return ob_get_clean();
}
add_shortcode( 'kweli_afya_report', 'kweli_afya_report_shortcode' );

/* ---------- Settings › Kweli Afya ---------- */

function kweli_afya_register_setting() {
	register_setting(
		'kweli_afya',
		KWELI_AFYA_OPTION,
		array(
			'type'              => 'string',
			'sanitize_callback' => 'esc_url_raw',
			'default'           => '',
		)
	);
}
add_action( 'admin_init', 'kweli_afya_register_setting' );

function kweli_afya_settings_menu() {
	add_options_page( 'Kweli Afya', 'Kweli Afya', 'manage_options', 'kweli-afya', 'kweli_afya_settings_page' );
}
add_action( 'admin_menu', 'kweli_afya_settings_menu' );

function kweli_afya_settings_page() {
	if ( ! current_user_can( 'manage_options' ) ) {
		return;
	}
	?>
	<div class="wrap">
		<h1>Kweli Afya report form</h1>
		<form method="post" action="options.php">
			<?php settings_fields( 'kweli_afya' ); ?>
			<table class="form-table" role="presentation">
				<tr>
					<th scope="row"><label for="kweli_afya_form_url">Form address</label></th>
					<td>
						<input type="url" class="regular-text" id="kweli_afya_form_url" name="<?php echo esc_attr( KWELI_AFYA_OPTION ); ?>"
							value="<?php echo esc_attr( get_option( KWELI_AFYA_OPTION, '' ) ); ?>"
							placeholder="https://your-account.github.io/kweli-afya/">
						<p class="description">Where the report form is hosted. Then add <code>[kweli_afya_report]</code> to a page, or <code>[kweli_afya_report lang="sw"]</code> to open it in Kiswahili.</p>
					</td>
				</tr>
			</table>
			<?php submit_button(); ?>
		</form>
	</div>
	<?php
}

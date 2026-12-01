/* Apply the compact, hash-pinned Bluetooth daemon update before launchd starts. */
struct xuanyuan_bt_delta {
	char magic[8];
	uint32_t original_bytes;
	uint32_t updated_bytes;
	uint32_t records;
	uint8_t before[SHA256_DIGEST_LENGTH];
	uint8_t after[SHA256_DIGEST_LENGTH];
};

static int
xuanyuan_bt_file(vnode_t file, uint8_t *data, size_t size, vfs_context_t ctx)
{
	int remaining = 0;
	int error = vn_rdwr(UIO_READ, file, (caddr_t)data, (int)size, 0, UIO_SYSSPACE,
	    0, vfs_context_ucred(ctx), &remaining, vfs_context_proc(ctx));
	return error ? error : remaining ? EIO : 0;
}

static int
xuanyuan_bt_size(vnode_t file, size_t limit, size_t *size, vfs_context_t ctx)
{
	struct vnode_attr attributes;
	VATTR_INIT(&attributes);
	VATTR_WANTED(&attributes, va_data_size);
	int error = vnode_getattr(file, &attributes, ctx);
	if (error) {
		return error;
	}
	if (vnode_vtype(file) != VREG || !VATTR_IS_SUPPORTED(&attributes, va_data_size) ||
	    !attributes.va_data_size || attributes.va_data_size > limit) {
		return EINVAL;
	}
	*size = (size_t)attributes.va_data_size;
	return 0;
}

static bool
xuanyuan_bt_digest(const void *data, size_t size, const uint8_t *expected)
{
	SHA256_CTX context;
	uint8_t actual[SHA256_DIGEST_LENGTH];
	SHA256_Init(&context);
	SHA256_Update(&context, data, size);
	SHA256_Final(actual, &context);
	return memcmp(actual, expected, sizeof(actual)) == 0;
}

static int
xuanyuan_bt_delta_apply(const struct xuanyuan_bt_delta *header, const uint8_t *delta,
    size_t delta_size, uint8_t *daemon)
{
	size_t next = sizeof(*header), previous_end = 0;
	for (uint32_t i = 0; i < header->records; ++i) {
		uint32_t range[2];
		if (delta_size - next < sizeof(range)) {
			return EINVAL;
		}
		memcpy(range, delta + next, sizeof(range));
		next += sizeof(range);
		const size_t offset = range[0], count = range[1];
		if (offset < previous_end || offset > header->updated_bytes || !count ||
		    count > header->updated_bytes - offset || count > delta_size - next) {
			return EINVAL;
		}
		memcpy(daemon + offset, delta + next, count);
		next += count;
		previous_end = offset + count;
	}
	return next == delta_size && xuanyuan_bt_digest(daemon, header->updated_bytes, header->after) ? 0 : EINVAL;
}

static int
xuanyuan_bt_stage_daemon(vfs_context_t ctx)
{
	static const char delta_path[] = "/private/var/ngpu/bluetooth-runtime/bluetoothd.delta";
	static const char original_path[] = "/usr/sbin/bluetoothd";
	static const char updated_path[] = "/private/var/ngpu/bluetooth-bin/bluetoothd";
	const size_t max_daemon = 16 * 1024 * 1024;
	vnode_t input = NULLVP, stock = NULLVP;
	uint8_t *delta = NULL, *daemon = NULL;
	size_t delta_bytes = 0, stock_bytes = 0, daemon_bytes = 0;
	struct xuanyuan_bt_delta header;
	int error = vnode_open(delta_path, FREAD | O_NOFOLLOW, 0, 0, &input, ctx);
	if (error) {
		return error;
	}
	if ((error = xuanyuan_bt_size(input, 512 * 1024, &delta_bytes, ctx))) {
		goto done;
	}
	if (delta_bytes < sizeof(header)) {
		error = EINVAL;
		goto done;
	}
	delta = kalloc_data(delta_bytes, Z_WAITOK);
	if (!delta) {
		error = ENOMEM;
		goto done;
	}
	if ((error = xuanyuan_bt_file(input, delta, delta_bytes, ctx))) {
		goto done;
	}
	memcpy(&header, delta, sizeof(header));
	if (memcmp(header.magic, "XBTDEL01", 8) || !header.original_bytes || !header.updated_bytes ||
	    header.original_bytes > max_daemon || header.updated_bytes > max_daemon ||
	    !header.records || header.records > 256) {
		error = EINVAL;
		goto done;
	}
	if ((error = vnode_open(original_path, FREAD | O_NOFOLLOW, 0, 0, &stock, ctx)) ||
	    (error = xuanyuan_bt_size(stock, max_daemon, &stock_bytes, ctx))) {
		goto done;
	}
	if (stock_bytes != header.original_bytes) {
		error = EINVAL;
		goto done;
	}
	daemon_bytes = MAX(stock_bytes, header.updated_bytes);
	daemon = kalloc_data(daemon_bytes, Z_WAITOK | Z_ZERO);
	if (!daemon) {
		error = ENOMEM;
		goto done;
	}
	if ((error = xuanyuan_bt_file(stock, daemon, stock_bytes, ctx))) {
		goto done;
	}
	if (!xuanyuan_bt_digest(daemon, stock_bytes, header.before)) {
		error = EINVAL;
		goto done;
	}
	if (!(error = xuanyuan_bt_delta_apply(&header, delta, delta_bytes, daemon))) {
		error = native_gpu_addon_write(updated_path, daemon, header.updated_bytes, 0755, ctx);
		if (error == -1) {
			error = 0;
		}
	}
done:
	if (stock) {
		vnode_close(stock, FREAD, ctx);
	}
	vnode_close(input, FREAD, ctx);
	if (daemon) {
		kfree_data(daemon, daemon_bytes);
	}
	if (delta) {
		kfree_data(delta, delta_bytes);
	}
	return error;
}

volatile int xuanyuan_bt_userland_stage;
volatile int xuanyuan_bt_userland_error;

static void
xuanyuan_bt_mount_runtime(proc_t p, user_addr_t scratch)
{
	const int result = xuanyuan_bt_stage_daemon(vfs_context_current());
	xuanyuan_bt_userland_error = result;
	if (result) {
		printf("XGPU XBT RUNTIME stage-daemon=%d\n", result);
		return;
	}
	xuanyuan_bt_userland_stage = 1;
	static const char libraries[] = "/private/var/ngpu/bluetooth-lib", lib_target[] = "/usr/lib";
	static const char binaries[] = "/private/var/ngpu/bluetooth-bin", bin_target[] = "/usr/sbin";
	volatile int lib_stage = 0, lib_error = -1, bin_stage = 0, bin_error = -1;
	native_gpu_addon_mount(p, scratch, 0x600, libraries, sizeof(libraries),
	    lib_target, sizeof(lib_target), "/usr/lib/dyld", "/usr/lib/QcaBTType0.dylib", &lib_stage, &lib_error);
	if (lib_stage == 5 && !lib_error) {
		xuanyuan_bt_userland_stage = 2;
		native_gpu_addon_mount(p, scratch, 0x600, binaries, sizeof(binaries),
		    bin_target, sizeof(bin_target), "/usr/sbin/notifyd", "/usr/sbin/QcaBluetooth.runtime", &bin_stage, &bin_error);
		xuanyuan_bt_userland_error = bin_error;
		if (bin_stage == 5 && !bin_error) {
			xuanyuan_bt_userland_stage = 3;
		}
	} else {
		xuanyuan_bt_userland_error = lib_error;
	}
	printf("XGPU XBT RUNTIME lib=%d/%d bin=%d/%d\n", lib_stage, lib_error, bin_stage, bin_error);
}

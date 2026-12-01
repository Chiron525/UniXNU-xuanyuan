#!/usr/bin/env python3
"""Stage the stock Safari bundle and its UI replay in the private route4 build."""

import difflib
from pathlib import Path
import sys


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"The expected source anchor changed: {old!r}")
    return source.replace(old, new, 1)


def prepare_kernel(source):
    source = replace_once(source,
        'native_ls_store_drop(proc_t p, user_addr_t scratch)\n{\n'
        '\tstatic const char marker[] = "/private/var/ngpu/ls-store-rebuilt-1";',
        'native_ls_store_drop(proc_t p, user_addr_t scratch, const char *marker)\n{')
    source = replace_once(source, 'native_ls_store_drop(p, scratch);',
        'native_ls_store_drop(p, scratch, "/private/var/ngpu/ls-store-rebuilt-1");')

    start = source.index('static int\nnative_staged_apps_mkdir(')
    end = source.index('\n\n\n/*', source.index('static void\nnative_staged_apps_prepare('))
    staging = source[start:end]
    staging = replace_once(staging,
        'native_staged_apps_mkdir(proc_t p, user_addr_t scratch, const char *path)',
        'native_staged_apps_mkdir(proc_t p, user_addr_t scratch, const char *path, uid_t owner)')
    staging = replace_once(staging,
        'uint32_t chunk, vfs_context_t ctx)\n{\n\tint error = VNOP_OPEN(source, FREAD, ctx);',
        'uint32_t chunk, vfs_context_t ctx, uid_t owner)\n{\n\tint error = VNOP_OPEN(source, FREAD, ctx);')
    staging = staging.replace('VATTR_SET(&va, va_uid, NATIVE_STAGED_APPS_OWNER);',
        'VATTR_SET(&va, va_uid, owner);')
    staging = staging.replace('VATTR_SET(&va, va_gid, NATIVE_STAGED_APPS_OWNER);',
        'VATTR_SET(&va, va_gid, owner);')
    staging = replace_once(staging,
        'VATTR_SET(&va, va_mode, mode);\n\t\t\tVATTR_SET(&va, va_uid, owner);',
        'VATTR_SET(&va, va_mode, owner == 0 ? mode & 0755 : mode);\n\t\t\tVATTR_SET(&va, va_uid, owner);')
    staging = replace_once(staging,
        'uint8_t *entries, uint32_t entries_size, uint8_t *buffer, uint32_t chunk, vfs_context_t ctx)',
        'uint8_t *entries, uint32_t entries_size, uint8_t *buffer, uint32_t chunk, vfs_context_t ctx, uid_t owner)')
    staging = replace_once(staging, 'child_error = native_staged_apps_mkdir(p, scratch, path);',
        'child_error = native_staged_apps_mkdir(p, scratch, path, owner);')
    staging = replace_once(staging, 'native_staged_apps_file(child, path, mode, buffer, chunk, ctx)',
        'native_staged_apps_file(child, path, mode, buffer, chunk, ctx, owner)')
    staging = replace_once(staging, 'vfs_context_t ctx)\n{\n\tconst uint32_t entries_size = 8192;',
        'vfs_context_t ctx, uid_t owner)\n{\n\tconst uint32_t entries_size = 8192;')
    if staging.count('entries_size, buffer, chunk, ctx);') != 2:
        raise ValueError('The staged app directory walk changed')
    staging = staging.replace('entries_size, buffer, chunk, ctx);', 'entries_size, buffer, chunk, ctx, owner);')

    prepare = 'static void\nnative_staged_apps_prepare(proc_t p, user_addr_t scratch, mount_t data_mount)'
    staging = replace_once(staging, prepare, r'''/* Data already records first-boot migration complete. Publish the one stock app
 * as a read-only system bundle before LaunchServices builds its registration. */
static const char native_safari_store[] = "/private/var/ngpu/system-apps-safari-24A446";
static void
native_safari_publish(proc_t p, user_addr_t scratch)
{
	static const char applications[] = "/Applications";
	volatile int stage = 0, status = 0;
	native_gpu_addon_mount(p, scratch, 0x600, native_safari_store, sizeof(native_safari_store),
	    applications, sizeof(applications), "/Applications/Preferences.app/Info.plist",
	    "/Applications/MobileSafari.app/Info.plist", &stage, &status);
	if (stage == 5) {
		native_ls_store_drop(p, scratch, "/private/var/ngpu/ls-store-safari-24A446");
	}
	printf("XGPU SAFARI publish=%d error=%d ls=%d\n", stage, status, native_ls_store_status);
}

''' + prepare)
    staging = replace_once(staging,
        'uint32_t enabled = 0;\n\tif (!PE_parse_boot_argn("staged-apps", &enabled, sizeof(enabled)) || enabled != 1) {\n'
        '\t\treturn;\n\t}', r'''uint32_t enabled = 2;
	(void)PE_parse_boot_argn("staged-apps", &enabled, sizeof(enabled));
	if (enabled != 1 && enabled != 2) {
		return;
	}
	const bool safari_only = enabled == 2;
	const uid_t owner = safari_only ? 0 : NATIVE_STAGED_APPS_OWNER;
	const char *marker_path = safari_only ? "/private/var/ngpu/.safari-24A446-ready" : native_staged_apps_marker;''')
    staging = replace_once(staging, 'vnode_lookup(native_staged_apps_marker, VNODE_LOOKUP_NOFOLLOW, &vp, ctx)',
        'vnode_lookup(marker_path, VNODE_LOOKUP_NOFOLLOW, &vp, ctx)')
    staging = replace_once(staging, '\t\tnative_staged_apps_stage = 3;\n\t\treturn;', r'''		native_staged_apps_stage = 3;
		if (safari_only) {
			native_safari_publish(p, scratch);
		}
		return;''')
    staging = replace_once(staging, '\tif (!error && vnode_vtype(vp) != VDIR) {', r'''	if (!error && safari_only) {
		vnode_t app = NULLVP;
		error = vnode_lookupat("MobileSafari.app", VNODE_LOOKUP_NOFOLLOW | VNODE_LOOKUP_NOCROSSMOUNT, &app, ctx, vp);
		vnode_put(vp);
		vp = app;
	}
	if (!error && vnode_vtype(vp) != VDIR) {''')
    staging = replace_once(staging,
        '\t\tstrlcpy(path, "/private/var/staged_system_apps", MAXPATHLEN);\n'
        '\t\terror = native_staged_apps_mkdir(p, scratch, path);', r'''		strlcpy(path, safari_only ? native_safari_store : "/private/var/staged_system_apps", MAXPATHLEN);
		error = native_staged_apps_mkdir(p, scratch, path, owner);
		if (!error && safari_only) {
			strlcat(path, "/MobileSafari.app", MAXPATHLEN);
			error = native_staged_apps_mkdir(p, scratch, path, owner);
		}''')
    staging = replace_once(staging, 'native_staged_apps_walk(p, scratch, vp, path, MAXPATHLEN, buffer, chunk, ctx);',
        'native_staged_apps_walk(p, scratch, vp, path, MAXPATHLEN, buffer, chunk, ctx, owner);')
    staging = replace_once(staging, 'vnode_open(native_staged_apps_marker, O_CREAT', 'vnode_open(marker_path, O_CREAT')
    staging = replace_once(staging, '\tvnode_put(vp);\n}', r'''	vnode_put(vp);
	if (safari_only && native_staged_apps_stage == 2) {
		native_safari_publish(p, scratch);
	}
}

static const char *
xy_find_sub(const char *hay, size_t hlen, const char *needle)
{
	size_t nlen = strlen(needle);
	if (!nlen || hlen < nlen) {
		return NULL;
	}
	for (size_t i = 0; i <= hlen - nlen; i++) {
		if (memcmp(hay + i, needle, nlen) == 0) {
			return hay + i;
		}
	}
	return NULL;
}

static void
xy_print_sanitized(const char *tag, const char *buf, size_t len)
{
	for (size_t off = 0; off < len; off += 160u) {
		size_t n = len - off;
		if (n > 160u) {
			n = 160u;
		}
		char line[161];
		for (size_t i = 0; i < n; i++) {
			char c = buf[off + i];
			line[i] = (c >= ' ' && c <= '~') ? c : ' ';
		}
		line[n] = '\0';
		printf("XGPU %s %s\n", tag, line);
	}
}

static void
xy_dump_crash_window(const char *tag, const char *buf, size_t len, const char *needle, size_t win, size_t before)
{
	const char *p = xy_find_sub(buf, len, needle);
	if (!p) {
		return;
	}
	size_t pos = (size_t)(p - buf);
	size_t start = pos > before ? pos - before : 0;
	size_t n = len - start;
	if (n > win) {
		n = win;
	}
	xy_print_sanitized(tag, buf + start, n);
}

static void
xy_dump_crash_file(vnode_t dir, const char *name, vfs_context_t ctx, char *buf, size_t buf_sz)
{
	vnode_t child = NULLVP;
	if (vnode_lookupat(name, VNODE_LOOKUP_NOFOLLOW | VNODE_LOOKUP_NOCROSSMOUNT, &child, ctx, dir) != 0) {
		return;
	}
	if (vnode_vtype(child) != VREG) {
		vnode_put(child);
		return;
	}
	struct vnode_attr va;
	VATTR_INIT(&va);
	VATTR_WANTED(&va, va_data_size);
	uint64_t fsize = 0;
	if (vnode_getattr(child, &va, ctx) == 0 && VATTR_IS_SUPPORTED(&va, va_data_size)) {
		fsize = va.va_data_size;
	}
	if (VNOP_OPEN(child, FREAD, ctx) != 0) {
		vnode_put(child);
		return;
	}
	int resid = 0;
	int err = vn_rdwr(UIO_READ, child, (caddr_t)buf, (int)buf_sz, 0, UIO_SYSSPACE, IO_NOAUTH,
	    vfs_context_ucred(ctx), &resid, vfs_context_proc(ctx));
	int got = (!err && resid <= (int)buf_sz) ? ((int)buf_sz - resid) : 0;
	printf("XGPU CRASH_OPEN %s size=%llu head=%d\n", name, (unsigned long long)fsize, got);
	int exc_found = 0;
	if (got > 0) {
		size_t ugot = (size_t)got;
		xy_print_sanitized("CRASH_HDR", buf, ugot < 320u ? ugot : 320u);
		if (xy_find_sub(buf, ugot, "\"exception\"") || xy_find_sub(buf, ugot, "exception")) {
			xy_dump_crash_window("CRASH_EXC", buf, ugot, "exception", 960u, 0);
			exc_found = 1;
		}
		xy_dump_crash_window("CRASH_TERM", buf, ugot, "termination", 480u, 0);
		xy_dump_crash_window("CRASH_ASI", buf, ugot, "\"asi\"", 320u, 0);
		xy_dump_crash_window("CRASH_FRM", buf, ugot, "\"triggered\":true", 640u, 320u);
	}
	if (fsize > (uint64_t)buf_sz && !exc_found) {
		off_t tail_off = (off_t)(fsize - (uint64_t)buf_sz);
		resid = 0;
		err = vn_rdwr(UIO_READ, child, (caddr_t)buf, (int)buf_sz, tail_off, UIO_SYSSPACE, IO_NOAUTH,
		    vfs_context_ucred(ctx), &resid, vfs_context_proc(ctx));
		int tgot = (!err && resid <= (int)buf_sz) ? ((int)buf_sz - resid) : 0;
		if (tgot > 0) {
			size_t utgot = (size_t)tgot;
			xy_dump_crash_window("CRASH_EXC", buf, utgot, "exception", 960u, 0);
			xy_dump_crash_window("CRASH_TERM", buf, utgot, "termination", 480u, 0);
			xy_dump_crash_window("CRASH_ASI", buf, utgot, "\"asi\"", 320u, 0);
			xy_dump_crash_window("CRASH_FLT", buf, utgot, "faultingThread", 480u, 0);
			xy_dump_crash_window("CRASH_FRM", buf, utgot, "\"triggered\":true", 640u, 320u);
		}
	}
	VNOP_CLOSE(child, FREAD, ctx);
	vnode_put(child);
}

static void
xy_dump_crash_dir(const char *dir_path, vfs_context_t ctx, uint8_t *entries, uint32_t entries_size,
    char *buf, size_t buf_sz, int *dumped_count)
{
	vnode_t dir = NULLVP;
	if (vnode_lookup(dir_path, VNODE_LOOKUP_NOFOLLOW, &dir, ctx) != 0) {
		return;
	}
	if (vnode_vtype(dir) != VDIR) {
		vnode_put(dir);
		return;
	}
	if (VNOP_OPEN(dir, FREAD, ctx) != 0) {
		vnode_put(dir);
		return;
	}
	int listed = 0;
	off_t offset = 0;
	for (int eof = 0, error = 0; !error && !eof;) {
		uio_t uio = uio_create(1, offset, UIO_SYSSPACE, UIO_READ);
		if (!uio) {
			break;
		}
		uio_addiov(uio, CAST_USER_ADDR_T(entries), entries_size);
		int count = 0;
		error = vnode_readdir64(dir, uio, VNODE_READDIR_EXTENDED, &eof, &count, ctx);
		uint32_t filled = entries_size - (uint32_t)uio_resid(uio);
		offset = uio_offset(uio);
		uio_free(uio);
		if (error || !filled) {
			break;
		}
		for (uint32_t at = 0; at + offsetof(struct direntry, d_name) < filled;) {
			struct direntry *entry = (struct direntry *)(entries + at);
			if (!entry->d_reclen || at + entry->d_reclen > filled) {
				error = EINVAL;
				break;
			}
			at += entry->d_reclen;
			const char *name = entry->d_name;
			if (!entry->d_ino || !strcmp(name, ".") || !strcmp(name, "..")) {
				continue;
			}
			if (listed < 24) {
				printf("XGPU CRASH_FILE %s/%s\n", dir_path, name);
				listed++;
			}
			size_t nlen = strlen(name);
			if (*dumped_count < 4 &&
			    (xy_find_sub(name, nlen, "Safari") || xy_find_sub(name, nlen, "WebKit") ||
			    xy_find_sub(name, nlen, "BrowserEngine") || xy_find_sub(name, nlen, "Jetsam"))) {
				(*dumped_count)++;
				xy_dump_crash_file(dir, name, ctx, buf, buf_sz);
			}
		}
	}
	VNOP_CLOSE(dir, FREAD, ctx);
	vnode_put(dir);
}

void xuanyuan_dump_safari_crashes(void);
void
xuanyuan_dump_safari_crashes(void)
{
	vfs_context_t ctx = vfs_context_current();
	uint8_t *entries = kalloc_data(8192, Z_WAITOK);
	char *buf = kalloc_data(16384, Z_WAITOK);
	if (entries && buf) {
		int dumped = 0;
		xy_dump_crash_dir("/private/var/mobile/Library/Logs/CrashReporter", ctx, entries, 8192u, buf, 16384u, &dumped);
		xy_dump_crash_dir("/private/var/mobile/Library/Logs/CrashReporter/Retired", ctx, entries, 8192u, buf, 16384u, &dumped);
		xy_dump_crash_dir("/private/var/logs/CrashReporter", ctx, entries, 8192u, buf, 16384u, &dumped);
	}
	if (entries) {
		kfree_data(entries, 8192);
	}
	if (buf) {
		kfree_data(buf, 16384);
	}
}''')
    return source[:start] + staging + source[end:]


def prepare_replay(source):
    replay = Path(__file__).with_name('safari-ui-replay.inc').read_text()
    source = replace_once(source, 'static bool xy_ui_settings_icon(unsigned &x, unsigned &y)',
        'static bool xy_ui_settings_icon_in_column(unsigned center, unsigned &x, unsigned &y)')
    source = replace_once(source, 'unsigned left = 940u, right = 0, top = 520u, bottom = 0, count = 0;',
        'unsigned left = center + 88u, right = 0, top = 520u, bottom = 0, count = 0;')
    source = replace_once(source, 'for (unsigned col = 776u; col <= 924u; col += 4u)',
        'for (unsigned col = center - 76u; col <= center + 72u; col += 4u)')
    source = replace_once(source, 'static bool xy_ui_settings_visible()', '''static bool xy_ui_settings_icon(unsigned &x, unsigned &y)
{
    // The first row moves left when the suggestion widget is absent.
    return xy_ui_settings_icon_in_column(852u, x, y) || xy_ui_settings_icon_in_column(304u, x, y);
}

static bool xy_ui_settings_visible()''')
    source = replace_once(source, 'static void xy_ui_capture_settled(', replay + '\nstatic void xy_ui_capture_settled(')
    return replace_once(source,
        '    xy_ui_touch("verify-dismiss-notifications", 720, 3198, 1980);\n}',
        '    xy_ui_touch("verify-dismiss-notifications", 720, 3198, 1980);\n    xy_ui_verify_safari();\n}')


def main():
    tree, replay, patch = map(Path, sys.argv[1:])
    relative = 'bsd/kern/kern_exec.c'
    kernel = tree / '.cache/xnu-work' / relative
    original = kernel.read_text()
    updated = prepare_kernel(original)
    updated_replay = prepare_replay(replay.read_text())
    diff = difflib.unified_diff(original.splitlines(keepends=True), updated.splitlines(keepends=True),
        f'a/{relative}', f'b/{relative}')
    with patch.open('x', encoding='utf-8', newline='\n') as stream:
        stream.writelines(diff)
    kernel.write_text(updated, newline='\n')
    replay.write_text(updated_replay, newline='\n')


if __name__ == '__main__':
    main()

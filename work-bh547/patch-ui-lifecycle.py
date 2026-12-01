#!/usr/bin/env python3
"""Instrument UI service exits and signals in the local diagnostic kernel."""

from pathlib import Path
import sys


def insert(text, anchor, fragment):
    if text.count(anchor) != 1:
        raise ValueError(f"Expected one occurrence of {anchor!r}")
    return text.replace(anchor, fragment + anchor, 1)


def record_scheduler_timeout(timeout_path, syscall_path):
    timeout_source = timeout_path.read_text()
    panic_call = '\tpanic_plain("%s %s (start: %llu, end: %llu)%s", prefix, duration, start_mt, end_mt, cpi);'
    timeout_source = insert(timeout_source, panic_call, r'''	extern void xuanyuan_note_scheduler_timeout(unsigned, uint64_t, uint64_t, uint64_t);
	xuanyuan_note_scheduler_timeout((unsigned)type, gross_ns, net_ns, threshold_ns);
''')
    syscall_source = insert(syscall_path.read_text(), 'static uint32_t xy_panic_dump_once;', r'''static unsigned xy_timeout_state;
static unsigned xy_timeout_type;
static int xy_timeout_pid;
static uint64_t xy_timeout_gross_ns, xy_timeout_net_ns, xy_timeout_threshold_ns;

void xuanyuan_note_scheduler_timeout(unsigned, uint64_t, uint64_t, uint64_t);

void
xuanyuan_note_scheduler_timeout(unsigned type, uint64_t gross_ns, uint64_t net_ns, uint64_t threshold_ns)
{
	unsigned expected = 0;
	if (!__atomic_compare_exchange_n(&xy_timeout_state, &expected, 1u, false,
	    __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {
		return;
	}
	proc_t process = get_bsdtask_info(current_task());
	xy_timeout_type = type;
	xy_timeout_pid = process ? proc_getpid(process) : 0;
	xy_timeout_gross_ns = gross_ns;
	xy_timeout_net_ns = net_ns;
	xy_timeout_threshold_ns = threshold_ns;
	__atomic_store_n(&xy_timeout_state, 2u, __ATOMIC_RELEASE);
}

''')
    syscall_source = insert(syscall_source, '\tuint64_t f = fp;\n', r'''	if (__atomic_load_n(&xy_timeout_state, __ATOMIC_ACQUIRE) == 2u &&
	    !strcmp(fmt_buf, "%s %s (start: %llu, end: %llu)%s")) {
		n = snprintf(panic_buf + off, cap - off,
		    "timeout type=%u pid=%d gross-ns=%llu net-ns=%llu limit-ns=%llu\n",
		    xy_timeout_type, xy_timeout_pid, (unsigned long long)xy_timeout_gross_ns,
		    (unsigned long long)xy_timeout_net_ns, (unsigned long long)xy_timeout_threshold_ns);
		if (n > 0 && (size_t)n < cap - off) {
			off += (size_t)n;
		}
	}
''')
    timeout_path.write_text(timeout_source, newline="\n")
    syscall_path.write_text(syscall_source, newline="\n")


trace = r'''#include <pexpert/pexpert.h>

void xuanyuan_trace_ui_lifecycle(proc_t, const char *, int, os_reason_t);
unsigned xuanyuan_ui_backboard_abort_pid;

void
xuanyuan_trace_ui_lifecycle(proc_t p, const char *event, int status, os_reason_t reason)
{
	if (p == PROC_NULL || (strcmp(p->p_comm, "SpringBoard") &&
	    strcmp(p->p_comm, "backboardd") && strcmp(p->p_comm, "Preferences") &&
	    strcmp(p->p_comm, "MobileSafari") && strcmp(p->p_comm, "com.apple.WebKit") &&
	    strcmp(p->p_comm, "BrowserEngineKit"))) {
		return;
	}
	unsigned replay = 0;
	if (!PE_parse_boot_argn("xy-ui", &replay, sizeof(replay)) || replay != 2u) {
		return;
	}

	proc_t sender = current_proc();
	char detail[161] = {0};
	kcdata_iter_t payload = {0};
	if (reason && reason->osr_kcd_buf && reason->osr_bufsize) {
		kcdata_iter_t item = kcdata_iter(reason->osr_kcd_buf, reason->osr_bufsize);
		if (kcdata_iter_valid(item) && kcdata_iter_type(item) == KCDATA_BUFFER_BEGIN_OS_REASON) {
			payload = kcdata_iter_find_type(item, EXIT_REASON_USER_PAYLOAD);
			item = kcdata_iter_find_type(item, EXIT_REASON_USER_DESC);
			if (kcdata_iter_valid(item)) {
				const size_t limit = MIN(kcdata_iter_size(item), sizeof(detail) - 1u);
				const char *message = kcdata_iter_payload(item);
				for (size_t i = 0; i < limit && message[i]; i++) {
					char c = message[i];
					detail[i] = (c >= ' ' && c <= '~') ? c : ' ';
				}
			}
		}
	}
	extern void kprintf(const char *, ...);
	if (reason && reason->osr_namespace == OS_REASON_COREANIMATION &&
	    !strcmp(p->p_comm, "backboardd")) {
		__atomic_store_n(&xuanyuan_ui_backboard_abort_pid, (unsigned)proc_getpid(p),
		    __ATOMIC_RELEASE);
	}
	kprintf("XGPU XUI %s tick=%llu %s pid=%d sender=%d/%s status=%#x ns=%u code=%#llx flags=%#llx %.64s\n",
	    event, (unsigned long long)mach_absolute_time(), p->p_comm, proc_getpid(p),
	    sender ? proc_getpid(sender) : 0, sender ? sender->p_comm : "kernel", status,
	    reason ? reason->osr_namespace : 0u,
	    (unsigned long long)(reason ? reason->osr_code : 0),
	    (unsigned long long)(reason ? reason->osr_flags : 0), detail);
	if (detail[64]) {
		kprintf("XGPU XUI REASON %s %s pid=%d %s\n", event, p->p_comm, proc_getpid(p), detail);
	}
	if (reason && reason->osr_namespace == OS_REASON_COREANIMATION &&
	    reason->osr_code == 4 && !strcmp(p->p_comm, "backboardd") &&
	    kcdata_iter_valid(payload)) {
		const char *bytes = kcdata_iter_payload(payload);
		const size_t size = MIN(kcdata_iter_size(payload), 768u);
		for (size_t offset = 0; offset < size; offset += 128u) {
			const size_t count = MIN(size - offset, 128u);
			char line[129] = {0};
			for (size_t i = 0; i < count; i++) {
				const char c = bytes[offset + i];
				line[i] = (c >= ' ' && c <= '~') ? c : ' ';
			}
			kprintf("XGPU XUI CA_PAYLOAD pid=%d off=%u %s\n", proc_getpid(p),
			    (unsigned)offset, line);
		}
	}
}

'''


def main():
    if sys.argv[1:2] == ["--timeout"]:
        record_scheduler_timeout(*map(Path, sys.argv[2:]))
        return
    exit_path, signal_path, syscall_path = map(Path, sys.argv[1:])
    exit_source = insert(exit_path.read_text(), "static int initproc_spawned = 0;", trace)
    exit_source = insert(exit_source, "\tproc_prepareexit(p, rv, perf_notify);\n",
                         '\txuanyuan_trace_ui_lifecycle(p, "EXIT", rv, exit_reason);\n')

    signal_source = signal_path.read_text()
    signal_anchor = "\tif ((flavor & (PSIG_VFORK | PSIG_THREAD)) == 0) {\n\t\tproc_knote"
    signal_source = insert(signal_source, signal_anchor, r'''	if (signum == SIGKILL || signum == SIGTERM || signum == SIGABRT ||
	    signum == SIGILL || signum == SIGTRAP || signum == SIGBUS || signum == SIGSEGV) {
		extern void xuanyuan_trace_ui_lifecycle(proc_t, const char *, int, os_reason_t);
		xuanyuan_trace_ui_lifecycle(sig_proc, "SIGNAL", signum, signal_reason);
	}

''')
    syscall_source = syscall_path.read_text()
    old = r'''	unsigned ui_trap = 0;
	if (!PE_parse_boot_argn("xy-ui-trap", &ui_trap, sizeof(ui_trap)) || ui_trap != 1) {
		return;
	}
	char service[32] = {0};
	proc_selfname(service, sizeof(service));
	if (strcmp(service, "liveactivitiesd") == 0 || strcmp(service, "profiled") == 0) {
'''
    new = r'''	unsigned ui_trap = 0, replay = 0;
	const bool service_trace = PE_parse_boot_argn("xy-ui-trap", &ui_trap, sizeof(ui_trap)) && ui_trap == 1;
	const bool stress_trace = PE_parse_boot_argn("xy-ui", &replay, sizeof(replay)) && replay == 2;
	if (!service_trace && !stress_trace) {
		return;
	}
	char service[32] = {0};
	proc_selfname(service, sizeof(service));
	if ((service_trace && (strcmp(service, "liveactivitiesd") == 0 || strcmp(service, "profiled") == 0)) ||
	    (stress_trace && (strcmp(service, "SpringBoard") == 0 || strcmp(service, "backboardd") == 0 ||
	    strcmp(service, "Preferences") == 0 || strcmp(service, "MobileSafari") == 0 ||
	    strcmp(service, "com.apple.WebKit") == 0 || strcmp(service, "BrowserEngineKit") == 0))) {
'''
    if syscall_source.count(old) != 1:
        raise ValueError("Unexpected user breakpoint trace")
    syscall_path.write_text(syscall_source.replace(old, new, 1), newline="\n")
    exit_path.write_text(exit_source, newline="\n")
    signal_path.write_text(signal_source, newline="\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""bh-266b: build the A830 late archive with a pure-Python Mach-O late treatment (rename the
__DATA,__mod_init_func section and globalize the static initializer symbol), and compile the
C kit sources with a C-safe command."""
import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

V38 = Path("/root/work/xuanyuan-v38-irq-v44")
WSL = V38 / "Adreno830-wsl-port"
# Local overlay of the driver sources: the weak armcpu_spi definitions in A830Irq.cpp become
# chained fixup imports (lib_ordinal 253) in the native kernel, which the 24A446 prelinker
# refuses; make them strong in the overlay copy.
import shutil as _shutil
SRC = Path(os.environ.get("A830_SRC_DIR", "/root/work/xuanyuan-24A446/tmp/a830-src24-persist"))
if not SRC.exists():
    _shutil.copytree(WSL, SRC)
    for _f in SRC.rglob("*.cpp"):
        _t = _f.read_text(errors="replace")
        if "__attribute__((weak))" in _t:
            _f.write_text(_t.replace(" __attribute__((weak))", "").replace("__attribute__((weak)) ", ""), newline="\n")
            print("overlay: weak removed in", _f.name)
    # The 24A446 kernel's own ArmCpu driver exports armcpu_spi_attach/count/enable/disable.
    # Remove the A830 fallback definitions entirely; keeping them (weak or strong) either
    # causes chained fixup imports or duplicate symbols against build/armcpu/libArmCpu.a.
    _irq = SRC / "A830Irq.cpp"
    _t = _irq.read_text()
    _fallbacks = [
        '''extern "C" IOReturn armcpu_spi_attach(uint32_t,bool,void (*)(void *),void *,uint32_t *,uint64_t *)
{
    return kIOReturnUnsupported;
}
''',
        'extern "C" uint64_t armcpu_spi_count(uint32_t) {return 0;}\n',
        'extern "C" IOReturn armcpu_spi_disable(uint32_t) {return kIOReturnUnsupported;}\n',
        'extern "C" IOReturn armcpu_spi_enable(uint32_t) {return kIOReturnUnsupported;}\n',
    ]
    for _fb in _fallbacks:
        _t = _t.replace(_fb, "")
    _irq.write_text(_t, newline="\n")
    print("overlay: removed A830 armcpu_spi fallback definitions")
    # S0 progress markers: one call per stageInputs sub-step (boot-arg selected at runtime).
    _start = SRC / "Adreno830Start.cpp"
    _t = _start.read_text()
    if "xuanyuan_gpu_s0_marker" not in _t:
        _t = _t.replace('IOReturn stageInputs(Adreno830Device *d,Adreno830Failure *f)\n{\n',
                        'extern "C" void xuanyuan_gpu_s0_marker(unsigned);\n'
                        'IOReturn stageInputs(Adreno830Device *d,Adreno830Failure *f)\n{\n'
                        '    xuanyuan_gpu_s0_marker(101);\n', 1)
        _t = _t.replace('    /* SMEM socinfo (4.1.2): only the two readable ranges are ever touched. */\n',
                        '    xuanyuan_gpu_s0_marker(102);\n'
                        '    /* SMEM socinfo (4.1.2): only the two readable ranges are ever touched. */\n', 1)
        _t = _t.replace('    /* Speed-bin fuse (4.1.3): read and recorded; a failed read leaves the common table (no bin can match). */\n',
                        '    xuanyuan_gpu_s0_marker(103);\n'
                        '    /* Speed-bin fuse (4.1.3): read and recorded; a failed read leaves the common table (no bin can match). */\n', 1)
        _t = _t.replace('    /* The level table (4.1.4): the common levels, plus the matched bin\'s faster ones with pagani-gpu-speedbin=1. */\n',
                        '    xuanyuan_gpu_s0_marker(104);\n'
                        '    /* The level table (4.1.4): the common levels, plus the matched bin\'s faster ones with pagani-gpu-speedbin=1. */\n', 1)
        _t = _t.replace('    /* gen80000_gmu.bin blocks (4.7.1): the PREALLOC requests size the GMU memory of S3. */\n',
                        '    xuanyuan_gpu_s0_marker(105);\n'
                        '    /* gen80000_gmu.bin blocks (4.7.1): the PREALLOC requests size the GMU memory of S3. */\n', 1)
        _t = _t.replace('    return kIOReturnSuccess;\n}\n\n/* ===== S1: power',
                        '    xuanyuan_gpu_s0_marker(106);\n'
                        '    return kIOReturnSuccess;\n}\n\n/* ===== S1: power', 1)
        _start.write_text(_t, newline="\n")
        print("overlay: S0 markers inserted", _t.count("xuanyuan_gpu_s0_marker"))

    # Slow-stepped rails tracing (bh-298).
    _trace_rpmh = SRC / "platform/sm8750/Sm8750Rpmh.c"
    _rt = _trace_rpmh.read_text()
    if "xuanyuan_gpu_trace_step" not in _rt:
        _rt = _rt.replace('#include "Sm8750Rpmh.h"',
                          '#include "Sm8750Rpmh.h"\n'
                          'extern void xuanyuan_gpu_trace_step(unsigned);', 1)
        _rt = _rt.replace("    result->step = Sm8750RpmhStepLock;\n",
                          "    xuanyuan_gpu_trace_step(0);\n    result->step = Sm8750RpmhStepLock;\n", 1)
        _rt = _rt.replace("    Ctx ctx = {drv2, result};\n",
                          "    xuanyuan_gpu_trace_step(8);\n    Ctx ctx = {drv2, result};\n", 1)
        _rt = _rt.replace("    rc = transact(&ctx, cmds, n, wait_mask);\n    Sm8750RpmhDrv2Release();\n",
                          "    rc = transact(&ctx, cmds, n, wait_mask);\n    xuanyuan_gpu_trace_step(9);\n"
                          "    Sm8750RpmhDrv2Release();\n", 1)
        _rt = _rt.replace("    int rc = highest ? Sm8750RpmhArcTop(&res->mx, &mx) : Sm8750RpmhArcLevel(&res->mx, Sm8750RpmhLowSvs, &mx);\n",
                          "    xuanyuan_gpu_trace_step(10);\n"
                          "    int rc = highest ? Sm8750RpmhArcTop(&res->mx, &mx) : Sm8750RpmhArcLevel(&res->mx, Sm8750RpmhLowSvs, &mx);\n", 1)
        _rt = _rt.replace("    if ((rc = Sm8750RpmhRailRequest(res, mx, cx, raise, &request)) || (rc = host_send(host, &request)))\n",
                          "    xuanyuan_gpu_trace_step(11);\n"
                          "    if ((rc = Sm8750RpmhRailRequest(res, mx, cx, raise, &request)) || (rc = host_send(host, &request)))\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepHardware;\n",
                          "    xuanyuan_gpu_trace_step(1);\n    r->step = Sm8750RpmhStepHardware;\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepSelect;\n",
                          "    xuanyuan_gpu_trace_step(2);\n    r->step = Sm8750RpmhStepSelect;\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepIrqMask;\n",
                          "    xuanyuan_gpu_trace_step(3);\n    r->step = Sm8750RpmhStepIrqMask;\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepProgram;\n",
                          "    xuanyuan_gpu_trace_step(4);\n    r->step = Sm8750RpmhStepProgram;\n", 1)
        _rt = _rt.replace("    if (!rc)\n        rc = wr_checked(c, base + l.wait, wait_mask);\n",
                          "    xuanyuan_gpu_trace_step(5);\n"
                          "    if (!rc)\n        rc = wr_checked(c, base + l.wait, wait_mask);\n", 1)
        _rt = _rt.replace("        r->step = Sm8750RpmhStepTrigger;\n",
                          "        xuanyuan_gpu_trace_step(6);\n        r->step = Sm8750RpmhStepTrigger;\n", 1)
        _rt = _rt.replace("        r->step = Sm8750RpmhStepPoll;\n",
                          "        xuanyuan_gpu_trace_step(7);\n        r->step = Sm8750RpmhStepPoll;\n", 1)
        _rt = _rt.replace("    uint32_t mx = 0, cx = 0;\n",
                          "    xuanyuan_gpu_trace_step(12);\n    uint32_t mx = 0, cx = 0;\n", 1)
        _rt = _rt.replace("    host->mx_hlvl = mx;\n",
                          "    xuanyuan_gpu_trace_step(13);\n    host->mx_hlvl = mx;\n", 1)
        _trace_rpmh.write_text(_rt, newline="\n")
        print("overlay: rails trace steps inserted", _rt.count("xuanyuan_gpu_trace_step") - 1)

    # RPMH poll bound (bh-310).
    _poll_rpmh = SRC / "platform/sm8750/Sm8750Rpmh.c"
    _pt = _poll_rpmh.read_text()
    if "xuanyuan_gpu_rpmh_polls" not in _pt:
        _pt = _pt.replace('#include "Sm8750Rpmh.h"',
                          '#include "Sm8750Rpmh.h"\n'
                          'extern unsigned xuanyuan_gpu_rpmh_polls;', 1)
        _pt = _pt.replace("for (uint32_t p = 0; p < Sm8750RpmhPolls; p++) {",
                          "for (uint32_t p = 0; p < (xuanyuan_gpu_rpmh_polls ? xuanyuan_gpu_rpmh_polls : Sm8750RpmhPolls); p++) {", 1)
        _poll_rpmh.write_text(_pt, newline="\n")
        print("overlay: rpmh poll bound wired")

    # User-client open tracing (bh-380).
    _op = SRC / "NativeAdrenoPublish.cpp"
    if _op.exists():
        _opt = _op.read_text()
        if "XGPU OPEN gpu" not in _opt:
            _old_op = ("{\n"
                       "    return native_adreno_new_user_client(this,owningTask,securityID,type,properties,handler,0);\n"
                       "}")
            _new_op = ("{\n"
                       "    { static uint32_t _xyOpenTrace; if (_xyOpenTrace++ < 32u) "
                       "kprintf(\"XGPU OPEN gpu type=%u\\n\", unsigned(type)); }\n"
                       "    return native_adreno_new_user_client(this,owningTask,securityID,type,properties,handler,0);\n"
                       "}")
            if _opt.count(_old_op) == 1:
                _opt = _opt.replace(_old_op, _new_op, 1)
                _op.write_text(_opt, newline="\n")
                print("overlay: gpu open trace added")
    _oa = SRC / "NativeAdrenoAccelerator.cpp"
    if _oa.exists():
        _oat = _oa.read_text()
        if "XGPU OPEN accel" not in _oat:
            _old_oa = "    return native_adreno_new_user_client(this,owningTask,securityID,type,properties,handler,limit);\n"
            _new_oa = ("    { static uint32_t _xyOpenTrace; if (_xyOpenTrace++ < 32u) "
                       "kprintf(\"XGPU OPEN accel type=%u\\n\", unsigned(type)); }\n"
                       "    return native_adreno_new_user_client(this,owningTask,securityID,type,properties,handler,limit);\n")
            if _oat.count(_old_oa) == 1:
                _oat = _oat.replace(_old_oa, _new_oa, 1)
                _oa.write_text(_oat, newline="\n")
                print("overlay: accel open trace added")

    # Real-publish static-initializer fix (bh-370).
    _mi = SRC / "NativeAdrenoPublish.cpp"
    if _mi.exists():
        _mit = _mi.read_text()
        if "xy_publish_meta_init_once" not in _mit:
            # declarations right after the header include (anchor exists in the original source)
            _mit = _mit.replace('#include "NativeAdrenoPublish.h"',
                                '#include "NativeAdrenoPublish.h"\n'
                                'extern "C" void xy_publish_meta_init_once(void);\n'
                                'extern "C" void xy_publish_static_init2(void) __asm__(\"__GLOBAL__sub_I_NativeAdrenoPublish.cpp\");\n'
                                'extern "C" kmod_info_t g_kernel_kmod_info;', 1)
            # call it before the windows are created (real path only)
            _mit = _mit.replace("    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor(",
                                "    xy_publish_meta_init_once();\n"
                                "    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor(", 1)
            _mit = _mit.rstrip() + (
                "\n\nstatic bool xy_publish_meta_done = false;\n"
                "extern \"C\" void xy_publish_meta_init_once(void)\n"
                "{\n"
                "    if (xy_publish_meta_done) return;\n"
                "    xy_publish_meta_done = true;\n"
                "    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);\n"
                "    kprintf(\"XGPU P9 meta preMod=%u\\n\", unsigned(handle != nullptr));\n"
                "    if (!handle) return;\n"
                "    xy_publish_static_init2();\n"
                "    const OSReturn r = OSMetaClass::postModLoad(handle);\n"
                "    kprintf(\"XGPU P9 meta postMod=%d\\n\", int(r));\n"
                "}\n")
            _mi.write_text(_mit, newline="\n")
            print("overlay: real-publish meta init wired")

    # Static-initializer runner probes (bh-369).
    _sd = SRC / "Adreno830Start.cpp"
    if _sd.exists():
        _sdt = _sd.read_text()
        if "xy_driver_static_init(void)" not in _sdt:
            _sdt = _sdt.rstrip() + (
                "\n\nextern \"C\" void xy_adrenostart_static_init(void)\n"
                "    __asm__(\"__GLOBAL__sub_I_Adreno830Start.cpp\");\n"
                "extern \"C\" void xy_driver_static_init(void)\n"
                "{\n"
                "    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);\n"
                "    kprintf(\"XGPU XYTEST drv preMod=%u\\n\", unsigned(handle != nullptr));\n"
                "    if (!handle) return;\n"
                "    xy_adrenostart_static_init();\n"
                "    const OSReturn r = OSMetaClass::postModLoad(handle);\n"
                "    kprintf(\"XGPU XYTEST drv postMod=%d\\n\", int(r));\n"
                "}\n")
            _sd.write_text(_sdt, newline="\n")
            print("overlay: driver static-init runner added")
    _sp = SRC / "NativeAdrenoPublish.cpp"
    if _sp.exists():
        _spt = _sp.read_text()
        if "xy_publish_static_init(void)" not in _spt:
            _spt = _spt.rstrip() + (
                "\n\nextern \"C\" kmod_info_t g_kernel_kmod_info;\n"
                "extern \"C\" void xy_publish_static_init2(void)\n"
                "    __asm__(\"__GLOBAL__sub_I_NativeAdrenoPublish.cpp\");\n"
                "extern \"C\" void xy_publish_static_init(void)\n"
                "{\n"
                "    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);\n"
                "    kprintf(\"XGPU XYTEST pub preMod=%u\\n\", unsigned(handle != nullptr));\n"
                "    if (!handle) return;\n"
                "    xy_publish_static_init2();\n"
                "    const OSReturn r = OSMetaClass::postModLoad(handle);\n"
                "    kprintf(\"XGPU XYTEST pub postMod=%d\\n\", int(r));\n"
                "}\n")
            _sp.write_text(_spt, newline="\n")
            print("overlay: publish static-init runner added")

    # Driver-TU IOService probe (bh-368).
    _dp = SRC / "Adreno830Start.cpp"
    if _dp.exists():
        _dpt = _dp.read_text()
        if "XyDriverProbe" not in _dpt:
            _dpt = _dpt.rstrip() + (
                "\n\nclass XyDriverProbe : public IOService {\n"
                "    OSDeclareDefaultStructors(XyDriverProbe)\n"
                "};\n"
                "OSDefineMetaClassAndStructors(XyDriverProbe,IOService)\n"
                "\nextern \"C\" void xy_driver_probe_test(void)\n"
                "{\n"
                "    kprintf(\"XGPU XYTEST drv enter\\n\");\n"
                "    IOSleep(1000);\n"
                "    XyDriverProbe *probe = new XyDriverProbe;\n"
                "    const bool i = probe && probe->init();\n"
                "    const bool a = i && probe->attach((IOService *)IOService::getPlatform());\n"
                "    kprintf(\"XGPU XYTEST drv init=%u attach=%u\\n\", unsigned(i), unsigned(a));\n"
                "}\n")
            _dp.write_text(_dpt, newline="\n")
            print("overlay: XyDriverProbe added")

    # Same-TU minimal IOService subclass probe (bh-364).
    _pp = SRC / "NativeAdrenoPublish.cpp"
    if _pp.exists():
        _ppt = _pp.read_text()
        if "XyPublishProbe" not in _ppt:
            _ppt = _ppt.rstrip() + (
                "\n\nclass XyPublishProbe : public IOService {\n"
                "    OSDeclareDefaultStructors(XyPublishProbe)\n"
                "};\n"
                "OSDefineMetaClassAndStructors(XyPublishProbe,IOService)\n"
                "\nextern \"C\" void xy_publish_probe_test(void)\n"
                "{\n"
                "    XyPublishProbe *probe = new XyPublishProbe;\n"
                "    const bool i = probe && probe->init();\n"
                "    const bool a = i && probe->attach((IOService *)IOService::getPlatform());\n"
                "    kprintf(\"XGPU XYTEST pub init=%u attach=%u\\n\", unsigned(i), unsigned(a));\n"
                "}\n")
            # call the probe from the staged block when xgrs>=11
            _ppt = _ppt.replace("        if (xgstage >= 7 && xgstage < 11) {\n",
                                "        if (xgstage >= 11) { extern void xy_publish_probe_test(void); xy_publish_probe_test(); }\n"
                                "        if (xgstage >= 7) {\n", 1)
            _pp.write_text(_ppt, newline="\n")
            print("overlay: XyPublishProbe test added")

    # Resource-service parent option (bh-357).
    _xp = SRC / "NativeAdrenoPublish.cpp"
    if _xp.exists():
        _xpt = _xp.read_text()
        if "xgps" not in _xpt:
            _old_att = "    if(!service || !service->init() || !service->attach(IOService::getPlatform())) {\n"
            _new_att = ("    const bool xy_attach_ok = service && service->init() &&\n"
                        "        (xuanyuan_gpu_boot_u32(\"xgps\") ? service->attach(IOService::getResourceService())\n"
                        "                                        : service->attach(IOService::getPlatform()));\n"
                        "    if(!xy_attach_ok) {\n")
            if _xpt.count(_old_att) == 1:
                _xpt = _xpt.replace(_old_att, _new_att, 1)
                _xp.write_text(_xpt, newline="\n")
                print("overlay: xgps parent option inserted")
            else:
                print("xgps anchor miss:", _xpt.count(_old_att))

    # Whole-publish skip (bh-355).
    _sv = SRC / "NativeAdrenoPublish.cpp"
    if _sv.exists():
        _svt = _sv.read_text()
        if "SVC_SKIP" not in _svt:
            _old_sv = "    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor("
            _new_sv = ("    const unsigned xgstage = xuanyuan_gpu_boot_u32(\"xgrs\");\n"
                       "    if (xgstage >= 6) {\n"
                       "        kprintf(\"XGPU P9 SKIP xgrs=%u\\n\", xgstage);\n"
                       "        IOSleep(1500);\n"
                       "        if (xgstage >= 7) {\n"
                       "            NativeAdrenoGpuPublished *st = new NativeAdrenoGpuPublished;\n"
                       "            kprintf(\"XGPU P9 stage new=%u\\n\", st != nullptr);\n"
                       "            if (st && xgstage >= 8) {\n"
                       "                const bool i = st->init();\n"
                       "                kprintf(\"XGPU P9 stage init=%u\\n\", unsigned(i));\n"
                       "                if (i && xgstage >= 9) {\n"
                       "                    const bool a = (xgstage >= 10)\n"
                       "                        ? st->attach(IOService::getResourceService())\n"
                       "                        : st->attach(IOService::getPlatform());\n"
                       "                    kprintf(\"XGPU P9 stage attach=%u\\n\", unsigned(a));\n"
                       "                }\n"
                       "            }\n"
                       "        }\n"
                       "        return kIOReturnSuccess;\n"
                       "    }\n"
                       "    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor(")
            if _svt.count(_old_sv) == 1:
                _svt = _svt.replace(_old_sv, _new_sv, 1)
                _sv.write_text(_svt, newline="\n")
                print("overlay: whole-publish skip inserted")
            else:
                print("publish skip anchor miss:", _svt.count(_old_sv))

    # Accelerator skip gate (bh-353).
    _ag = SRC / "Adreno830Start.cpp"
    if _ag.exists():
        _agt = _ag.read_text()
        if "xgacc" not in _agt:
            _old_km = "    *report={};\n    report->step=1;\n"
            _new_km = ("    *report={};\n    report->step=1;\n"
                       "    if (xuanyuan_gpu_boot_u32(\"xgacc\")) {\n"
                       "        kprintf(\"XGPU A9 SKIPPED\\n\");\n"
                       "        report->step=4;\n"
                       "        return kIOReturnSuccess;\n"
                       "    }\n")
            if _agt.count(_old_km) == 1:
                _agt = _agt.replace(_old_km, _new_km, 1)
                _ag.write_text(_agt, newline="\n")
                print("overlay: accelerator skip gate inserted")
            else:
                print("accelerator gate anchor miss:", _agt.count(_old_km))

    # Property-write gating for the publish hang test (bh-352).
    _pr = SRC / "NativeAdrenoPublish.cpp"
    if _pr.exists():
        _prt2 = _pr.read_text()
        if "PROPSKIP" not in _prt2:
            _old_props = ('    service->setName("NativeAdrenoGpu");\n'
                          '    service->setProperty("NativeAdrenoCoherentImports",(unsigned long long)native_adreno_coherent_imports(),32);\n'
                          '    service->setProperty(NativeAdrenoImportCleanKey,1ULL,32);\n')
            _new_props = ('    if (xuanyuan_gpu_boot_u32("xgrs") >= 5) { kprintf("XGPU P9 PROPSKIP\\n"); }\n'
                          '    else {\n'
                          '    service->setName("NativeAdrenoGpu");\n'
                          '    service->setProperty("NativeAdrenoCoherentImports",(unsigned long long)native_adreno_coherent_imports(),32);\n'
                          '    service->setProperty(NativeAdrenoImportCleanKey,1ULL,32);\n'
                          '    }\n')
            if _prt2.count(_old_props) == 1:
                _prt2 = _prt2.replace(_old_props, _new_props, 1)
                _pr.write_text(_prt2, newline="\n")
                print("overlay: property skip gate inserted")
            else:
                print("property gate anchor miss:", _prt2.count(_old_props))

    # Async registerService option (bh-350).
    _ar2 = SRC / "NativeAdrenoPublish.cpp"
    if _ar2.exists():
        _a2t = _ar2.read_text()
        if "REGASYNC" not in _a2t:
            _a2t = _a2t.replace("service->registerService();",
                                'if (xuanyuan_gpu_boot_u32("xgrs") >= 4) { kprintf("XGPU P9 REGASYNC\\n"); service->registerService(kIOServiceAsynchronous); } else service->registerService();')
            _ar2.write_text(_a2t, newline="\n")
            print("overlay: async register option inserted")

    # Async registerService (bh-348).
    _ars = SRC / "NativeAdrenoPublish.cpp"
    if _ars.exists():
        _art = _ars.read_text()
        if "xy_async_register" not in _art:
            _art = _art.replace('#include "NativeAdrenoPublish.h"',
                                '#include "NativeAdrenoPublish.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);\n'
                                'extern "C" unsigned xuanyuan_gpu_boot_u32(const char *name);\n'
                                'extern "C" {\n'
                                'kern_return_t kernel_thread_start_priority(thread_continue_t continuation, void *parameter, uint8_t priority, thread_t *new_thread);\n'
                                'void thread_deallocate(thread_t thread);\n'
                                '}\n'
                                'class NativeAdrenoGpuPublished;\n'
                                'extern "C" int xy_async_register(NativeAdrenoGpuPublished *service);\n', 1)
            _art = _art.replace("    service->registerService();\n",
                                "    if (xuanyuan_gpu_boot_u32(\"xgrs\") >= 2 && xy_async_register(service) == 0) {\n"
                                "        kprintf(\"XGPU P9 register async\\n\");\n"
                                "    } else {\n"
                                "        service->registerService();\n"
                                "    }\n", 1)
            _art = _art.rstrip() + (
                "\n\nstatic NativeAdrenoGpuPublished *xy_pending_service;\n"
                "\nstatic void xy_register_thread_entry(void *param, wait_result_t result)\n"
                "{\n"
                "    (void)param; (void)result;\n"
                "    NativeAdrenoGpuPublished *svc = xy_pending_service;\n"
                "    kprintf(\"XGPU P9 register thread begin\\n\");\n"
                "    if (svc) {\n"
                "        svc->registerService();\n"
                "        kprintf(\"XGPU P9 register thread done\\n\");\n"
                "    }\n"
                "}\n"
                "\nextern \"C\" int xy_async_register(NativeAdrenoGpuPublished *service)\n"
                "{\n"
                "    thread_t thread = nullptr;\n"
                "    xy_pending_service = service;\n"
                "    if (kernel_thread_start_priority((thread_continue_t)xy_register_thread_entry,\n"
                "            nullptr, 46, &thread) != KERN_SUCCESS)\n"
                "        return -1;\n"
                "    thread_deallocate(thread);\n"
                "    return 0;\n"
                "}\n")
            _ars.write_text(_art, newline="\n")
            print("overlay: async register helper added")

    # Full GPU stop helper (bh-346).
    _stf = SRC / "Adreno830Start.cpp"
    if _stf.exists():
        _stft = _stf.read_text()
        if "adreno830_stop_gpu_full" not in _stft:
            _stft = _stft.rstrip() + ("\n\nextern \"C\" IOReturn adreno830_stop_gpu_full(void)\n"
                                      "{\n"
                                      "    IOReturn r=g830.gmu.forceOff();\n"
                                      '    kprintf("XGPU STOP full forceOff=0x%x\\n",r);\n'
                                      "    if(r==kIOReturnSuccess && g830.power_ops.cxPowerOff) {\n"
                                      "        uint32_t warnings=0;\n"
                                      "        r=g830.power_ops.cxPowerOff(g830.power_ops.context,&warnings);\n"
                                      '        kprintf("XGPU STOP full cxOff=0x%x warn=0x%x\\n",r,warnings);\n'
                                      "    }\n"
                                      "    return r;\n"
                                      "}\n")
            _stf.write_text(_stft, newline="\n")
            print("overlay: adreno830_stop_gpu_full added")

    # GMU force-off helper for the post-S9 watchdog experiment (bh-345).
    _sto = SRC / "Adreno830Start.cpp"
    if _sto.exists():
        _stt = _sto.read_text()
        if "adreno830_stop_gpu(void)" not in _stt:
            _stt = _stt.rstrip() + ("\n\nextern \"C\" IOReturn adreno830_stop_gpu(void)\n"
                                    "{\n"
                                    '    kprintf("XGPU STOP gmu forceOff\\n");\n'
                                    "    return g830.gmu.forceOff();\n"
                                    "}\n")
            _sto.write_text(_stt, newline="\n")
            print("overlay: adreno830_stop_gpu added")

    # S9 commit/device-lost gating (bh-342).
    _s9 = SRC / "Adreno830Start.cpp"
    if _s9.exists():
        _s9t = _s9.read_text()
        if "xgsc" not in _s9t:
            _s9t = _s9t.replace('#include "Adreno830Start.h"',
                                '#include "Adreno830Start.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);\n'
                                'extern "C" unsigned xuanyuan_gpu_boot_u32(const char *name);', 1)
            _s9t = _s9t.replace("    r=os().metal_commit?os().metal_commit(&d->metal):kIOReturnUnsupported;\n",
                                "    {\n"
                                "        const unsigned skipcommit=xuanyuan_gpu_boot_u32(\"xgsc\") || xuanyuan_gpu_boot_u32(\"xuanyuan-gpu-skipcommit\");\n"
                                "        if(skipcommit) { kprintf(\"XGPU C9 commit SKIPPED\\n\"); r=kIOReturnSuccess; }\n"
                                "        else r=os().metal_commit?os().metal_commit(&d->metal):kIOReturnUnsupported;\n"
                                "    }\n", 1)
            _s9t = _s9t.replace("        native_adreno_device_lost(A830ReasonPublish);\n",
                                '        kprintf("XGPU C9 device_lost skipped\\n");\n', 1)
            _s9t = _s9t.replace("    if(r!=kIOReturnSuccess) {\n        if(os().metal_discard)os().metal_discard();\n        return refuse(f,A830S9StepPublish,A830ReasonPublish,0,r,0,r);\n    }\n",
                                "    if(r!=kIOReturnSuccess) {\n        if(os().metal_discard)os().metal_discard();\n        return refuse(f,A830S9StepPublish,A830ReasonPublish,0,r,0,r);\n    }\n"
                                '    kprintf("XGPU C9 publish ok\\n");\n', 1)
            _s9.write_text(_s9t, newline="\n")
            print("overlay: S9 commit gating inserted")

    # Post-publish (S9 commit) tracing (bh-341).
    _stc = SRC / "Adreno830Start.cpp"
    if _stc.exists():
        _sct = _stc.read_text()
        if "XGPU C9" not in _sct:
            _sct = _sct.replace('#include "Adreno830Start.h"',
                                '#include "Adreno830Start.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _sct = _sct.replace("    r=os().metal_commit?os().metal_commit(&d->metal):kIOReturnUnsupported;\n",
                                '    kprintf("XGPU C9 commit begin\\n");\n'
                                "    r=os().metal_commit?os().metal_commit(&d->metal):kIOReturnUnsupported;\n",
                                1)
            _sct = _sct.replace("    s.aux[0]|=uint64_t(uint32_t(r))<<32;\n",
                                "    s.aux[0]|=uint64_t(uint32_t(r))<<32;\n"
                                '    kprintf("XGPU C9 commit=0x%x\\n",r);\n', 1)
            _stc.write_text(_sct, newline="\n")
            print("overlay: metal_commit traces inserted")

    # S9 registerService bypass (bh-340, boot-arg gated experiment).
    _pubr = SRC / "NativeAdrenoPublish.cpp"
    if _pubr.exists():
        _prt = _pubr.read_text()
        if "skipregister" not in _prt:
            _prt = _prt.replace('#include "NativeAdrenoPublish.h"',
                                '#include "NativeAdrenoPublish.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);\n'
                                'extern "C" int PE_parse_boot_argn(const char *name, void *value, int max_len);', 1)
            _prt = _prt.replace("    service->registerService();\n",
                                "    {\n"
                                "        unsigned skipreg=0;\n"
                                "        if(!PE_parse_boot_argn(\"xgsr\",&skipreg,sizeof(skipreg)))\n"
                                "            PE_parse_boot_argn(\"xuanyuan-gpu-skipregister\",&skipreg,sizeof(skipreg));\n"
                                "        if(skipreg) kprintf(\"XGPU P9 register SKIPPED\\n\");\n"
                                "        else service->registerService();\n"
                                "    }\n", 1)
            _pubr.write_text(_prt, newline="\n")
            print("overlay: registerService bypass wired")

    # S9 accelerator/publish phase spacing (bh-339).
    _acc = SRC / "Adreno830Start.cpp"
    if _acc.exists():
        _at = _acc.read_text()
        if "XGPU A9" not in _at:
            _at = _at.replace('#include "Adreno830Start.h"',
                              '#include "Adreno830Start.h"\n'
                              'extern "C" void kprintf(const char *fmt, ...);', 1)
            _at = _at.replace("    IOService *accelerator=native_adreno_accelerator_allocate();\n",
                              '    kprintf("XGPU A9 alloc begin\\n");\n'
                              "    IOService *accelerator=native_adreno_accelerator_allocate();\n",
                              1)
            _at = _at.replace("    if(!accelerator->init()) {accelerator->release();return kIOReturnError;}\n",
                              '    kprintf("XGPU A9 alloc=%p init begin\\n",(void*)accelerator);\n'
                              "    if(!accelerator->init()) {accelerator->release();return kIOReturnError;}\n",
                              1)
            _at = _at.replace("    metalAccelerator=accelerator;\n",
                              '    kprintf("XGPU A9 init done\\n");\n'
                              "    metalAccelerator=accelerator;\n", 1)
            _acc.write_text(_at, newline="\n")
            print("overlay: accelerator phase spacing inserted")
    _pubp = SRC / "NativeAdrenoPublish.cpp"
    if _pubp.exists():
        _ppt = _pubp.read_text()
        if "XGPU P9 begin" not in _ppt:
            _ppt = _ppt.replace('#include "NativeAdrenoPublish.h"',
                                '#include "NativeAdrenoPublish.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _ppt = _ppt.replace("    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor(",
                                '    kprintf("XGPU P9 begin\\n");\n'
                                "    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor(", 1)
            _ppt = _ppt.replace("    const IOReturn attached=submit->attachLocks(&locks);\n",
                                "    const IOReturn attached=submit->attachLocks(&locks);\n"
                                '    kprintf("XGPU P9 attachlocks=0x%x\\n",attached);\n', 1)
            _ppt = _ppt.replace("    NativeAdrenoGpuPublished *service=new NativeAdrenoGpuPublished;\n",
                                '    kprintf("XGPU P9 new service\\n");\n'
                                "    NativeAdrenoGpuPublished *service=new NativeAdrenoGpuPublished;\n", 1)
            _ppt = _ppt.replace("    g.vm=vm;g.submit=submit;g.ring=ring;g.clock=*clock;g.timer=timer;g.info=info;g.windows=windows;\n",
                                '    kprintf("XGPU P9 service ok\\n");\n'
                                "    g.vm=vm;g.submit=submit;g.ring=ring;g.clock=*clock;g.timer=timer;g.info=info;g.windows=windows;\n", 1)
            _ppt = _ppt.replace("    service->registerService();\n",
                                '    kprintf("XGPU P9 register\\n");\n'
                                "    service->registerService();\n"
                                '    kprintf("XGPU P9 done\\n");\n', 1)
            _pubp.write_text(_ppt, newline="\n")
            print("overlay: publish phase spacing inserted")

    # S9 publish path tracing (bh-338).
    _pubp = SRC / "NativeAdrenoPublish.cpp"
    if _pubp.exists():
        _ppt = _pubp.read_text()
        if "XGPU P9" not in _ppt:
            _ppt = _ppt.replace('#include "NativeAdrenoPublish.h"',
                                '#include "NativeAdrenoPublish.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _ppairs = [
                ("    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor(",
                 '    kprintf("XGPU P9 begin\\n");\n'
                 "    const NativeAdrenoClientWindow *windows=NativeAdrenoClientWindowsFor("),
                ("    const IOReturn attached=submit->attachLocks(&locks);\n",
                 "    const IOReturn attached=submit->attachLocks(&locks);\n"
                 '    kprintf("XGPU P9 attachlocks=0x%x\\n",attached);\n'),
                ("    NativeAdrenoGpuPublished *service=new NativeAdrenoGpuPublished;\n",
                 '    kprintf("XGPU P9 new service\\n");\n'
                 "    NativeAdrenoGpuPublished *service=new NativeAdrenoGpuPublished;\n"),
                ("    g.vm=vm;g.submit=submit;g.ring=ring;g.clock=*clock;g.timer=timer;g.info=info;g.windows=windows;\n",
                 '    kprintf("XGPU P9 service ok\\n");\n'
                 "    g.vm=vm;g.submit=submit;g.ring=ring;g.clock=*clock;g.timer=timer;g.info=info;g.windows=windows;\n"),
                ("    service->registerService();\n",
                 '    kprintf("XGPU P9 register\\n");\n'
                 "    service->registerService();\n"
                 '    kprintf("XGPU P9 done\\n");\n'),
            ]
            for _old, _new in _ppairs:
                if _ppt.count(_old) == 1:
                    _ppt = _ppt.replace(_old, _new, 1)
                else:
                    print("publish trace anchor miss:", _old.strip()[:48])
            _pubp.write_text(_ppt, newline="\n")
            print("overlay: publish path traces inserted")
    _startp = SRC / "Adreno830Start.cpp"
    if _startp.exists():
        _spt = _startp.read_text()
        if "XGPU P9 pre" not in _spt:
            _spt = _spt.replace('#include "Adreno830Start.h"',
                                '#include "Adreno830Start.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _spt = _spt.replace("    adreno830_status_step(A830S9StepPublish);\n",
                                "    adreno830_status_step(A830S9StepPublish);\n"
                                '    kprintf("XGPU P9 pre\\n");\n', 1)
            _spt = _spt.replace("    s.aux[0]=uint32_t(r);\n",
                                "    s.aux[0]=uint32_t(r);\n"
                                '    kprintf("XGPU P9 post=0x%x\\n",r);\n', 1)
            _startp.write_text(_spt, newline="\n")
            print("overlay: start publish call traces inserted")

    # Duplicate-symbol fixes for the real publish sources (bh-336/bh-337).
    _pub = SRC / "NativeAdrenoPublish.cpp"
    if _pub.exists():
        _ptx = _pub.read_text()
        for _block in (
            'extern "C" IOReturn native_gop_handoff_call(uint32_t,task_t,const void *,size_t,void *,size_t)\n'
            '{\n    return kIOReturnUnsupported;\n}\n',
            'extern "C" IOMemoryDescriptor *native_gop_handoff_memory(void)\n'
            '{\n    return nullptr;\n}\n',
            'extern "C" void native_gop_handoff_closed(task_t)\n{\n}\n',
        ):
            if _block in _ptx:
                _ptx = _ptx.replace(_block, "/* xuanyuan: duplicate weak fallback removed */\n", 1)
            else:
                print("overlay: publish fallback block miss", _block.splitlines()[0][:60])
        _ptx = _ptx.replace('extern "C" void adreno830_dcvs_submit(void) {}\n',
                            'extern "C" void adreno830_dcvs_submit(void);\n')
        _pub.write_text(_ptx, newline="\n")
        print("overlay: publish duplicate weak fallbacks removed")
    _status = SRC / "Adreno830Status.cpp"
    if _status.exists():
        _stx = _status.read_text()
        for _name in ("native_adreno_client_tick", "native_adreno_publish_status",
                      "native_adreno_report_rows"):
            _stx = _stx.replace(_name, "statuslocal_" + _name)
        _status.write_text(_stx, newline="\n")
        print("overlay: status duplicate definitions renamed TU-local")




    # GPU context output-bits override (bh-335).
    _st = SRC / "Adreno830Start.cpp"
    if _st.exists():
        _stt = _st.read_text()
        if "xuanyuan_gpu_output_bits" not in _stt:
            _stt = _stt.replace('#include "Adreno830Start.h"',
                                '#include "Adreno830Start.h"\n'
                                'extern "C" unsigned xuanyuan_gpu_output_bits;', 1)
            if _stt.count("gpu.output_bits=0;") == 1:
                _stt = _stt.replace("gpu.output_bits=0;", "gpu.output_bits=xuanyuan_gpu_output_bits;", 1)
                _st.write_text(_stt, newline="\n")
                print("overlay: output bits knob wired")
            else:
                print("output bits anchor miss:", _stt.count("gpu.output_bits=0;"))

    # GPU context allocation tracing (bh-333).
    _gc2 = SRC / "NativeAdrenoGpuContext.cpp"
    if _gc2.exists():
        _gt2 = _gc2.read_text()
        if "XGPU GA" not in _gt2:
            _gt2 = _gt2.replace('#include "NativeAdrenoGpuContext.h"',
                                '#include "NativeAdrenoGpuContext.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _reps = [
                ("        status=NativeAdrenoMemory::reservePoolBestEffort(bits,config.pool_mib,16,config.write_combined_pool,&pool_mib_);\n",
                 "        {status=NativeAdrenoMemory::reservePoolBestEffort(bits,config.pool_mib,16,config.write_combined_pool,&pool_mib_);\n"
                 "         kprintf(\"XGPU GA pool=0x%x mib=%u\\n\",status,pool_mib_);}\n"),
                ("    report->table_pages=uint32_t(pages);\n",
                 "    report->table_pages=uint32_t(pages);\n"
                 "    kprintf(\"XGPU GA tables=0x%x pages=%u\\n\",status,unsigned(pages));\n"),
                ("    if(!status)status=NativeAdrenoPrepareGuardTable(&guard_,bits);\n",
                 "    if(!status){status=NativeAdrenoPrepareGuardTable(&guard_,bits);\n"
                 "        kprintf(\"XGPU GA guard=0x%x\\n\",status);}\n"),
                ("        if(!status)status=buffers_[i].allocate(kBytes[i],bits,true,kBytes[i]);\n",
                 "        if(!status){status=buffers_[i].allocate(kBytes[i],bits,true,kBytes[i]);\n"
                 "            kprintf(\"XGPU GA buf=%u status=0x%x bytes=%u\\n\",i,status,unsigned(kBytes[i]));}\n"),
                ("    if(!status && !(alias_scratch_=IONewData(uint32_t,AliasScratchEntries)))status=kIOReturnNoMemory;\n",
                 "    if(!status){alias_scratch_=IONewData(uint32_t,AliasScratchEntries);\n"
                 "        kprintf(\"XGPU GA alias=%p entries=%u\\n\",(void*)alias_scratch_,unsigned(AliasScratchEntries));\n"
                 "        if(!alias_scratch_)status=kIOReturnNoMemory;}\n"),
            ]
            for _old, _new in _reps:
                if _gt2.count(_old) == 1:
                    _gt2 = _gt2.replace(_old, _new, 1)
                else:
                    print("alloc trace anchor miss:", _old.strip()[:48])
            _gc2.write_text(_gt2, newline="\n")
            print("overlay: GPU context allocation traces inserted")

    # SMMU memory prepare tracing (bh-332).
    _sm = SRC / "NativeAdrenoSmmuMemory.cpp"
    if _sm.exists():
        _smt = _sm.read_text()
        if "XGPU SM" not in _smt:
            _smt = _smt.replace('#include "NativeAdrenoSmmuMemory.h"',
                                '#include "NativeAdrenoSmmuMemory.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _pairs = [
                ("    if(status!=ArmSmmu4KSuccess)return status==ArmSmmu4KCapacity?kIOReturnNoResources:kIOReturnBadArgument;\n",
                 "    if(status!=ArmSmmu4KSuccess){kprintf(\"XGPU SM liveprep=%u\\n\",unsigned(status));return status==ArmSmmu4KCapacity?kIOReturnNoResources:kIOReturnBadArgument;}\n"),
                ("    status=ArmSmmu4KLiveAudit(arena,state,nullptr,0,&audit);\n",
                 "    status=ArmSmmu4KLiveAudit(arena,state,nullptr,0,&audit);\n"
                 "    kprintf(\"XGPU SM audit=%u\\n\",unsigned(status));\n"),
                ("    IOReturn result=memory->publishForDevice(0,state->tables.table_pages*4096,false);\n",
                 "    IOReturn result=memory->publishForDevice(0,state->tables.table_pages*4096,false);\n"
                 "    kprintf(\"XGPU SM publish=0x%x pages=%u\\n\",result,unsigned(state->tables.table_pages));\n"),
                ("    if(result==kIOReturnSuccess)result=memory->holdForDevice();\n",
                 "    if(result==kIOReturnSuccess)result=memory->holdForDevice();\n"
                 "    kprintf(\"XGPU SM hold=0x%x\\n\",result);\n"),
                ("    return NativeAdrenoBindSmmuVisibility(memory,visibility);\n",
                 "    const IOReturn rv=NativeAdrenoBindSmmuVisibility(memory,visibility);\n"
                 "    kprintf(\"XGPU SM bind=0x%x\\n\",rv);\n    return rv;\n"),
            ]
            for _old, _new in _pairs:
                if _smt.count(_old) == 1:
                    _smt = _smt.replace(_old, _new, 1)
                else:
                    print("smmu trace anchor miss:", _old.strip()[:48])
            _sm.write_text(_smt, newline="\n")
            print("overlay: SMMU memory prepare traces inserted")

    # GPU context bringUp status print (bh-331/bh-334).
    _gc = SRC / "NativeAdrenoGpuContext.cpp"
    if _gc.exists():
        _gct = _gc.read_text()
        if "XGPU GC2" not in _gct:
            _gct = _gct.replace('#include "NativeAdrenoGpuContext.h"',
                                '#include "NativeAdrenoGpuContext.h"\n'
                                'extern "C" void kprintf(const char *fmt, ...);', 1)
            _old = "    report->status=status;\n    return status;\n}"
            _new = ("    kprintf(\"XGPU GC2 status=0x%x step=%u pages=%u pool=%u buf0=%u alias=%u tabmap=%u spans=%u\\n\",\n"
                    "        status, report->step, unsigned(report->table_pages), pool_mib_,\n"
                    "        unsigned(buffers_[0].mapping() != nullptr), unsigned(alias_scratch_ != nullptr),\n"
                    "        unsigned(tables_.mapping() != nullptr), report->spans);\n"
                    "    report->status=status;\n    return status;\n}")
            if _gct.count(_old) == 1:
                _gct = _gct.replace(_old, _new, 1)
                _gc.write_text(_gct, newline="\n")
                print("overlay: GPU context GC2 print inserted")
            else:
                print("GPU context status anchor miss:", _gct.count(_old))


    # GPUCC power-on stage tracing (bh-316, anchors from the real overlay text).
    _pw = SRC / "platform/sm8750/Sm8750GpuPower.c"
    if _pw.exists():
        _pwtext = _pw.read_text()
        if "xuanyuan_gpu_trace_step" not in _pwtext:
            _pwtext = _pwtext.replace('#include "Sm8750GpuPower.h"',
                                      '#include "Sm8750GpuPower.h"\n'
                                      'extern void xuanyuan_gpu_trace_step(unsigned);', 1)
            _map = [
                ("    trace->step = Sm8750GpuStepGccAhb;\n",
                 "    trace->step = Sm8750GpuStepGccAhb;\n    xuanyuan_gpu_trace_step(30);\n"),
                ("    trace->step = Sm8750GpuStepResets;\n",
                 "    trace->step = Sm8750GpuStepResets;\n    xuanyuan_gpu_trace_step(31);\n"),
                ("    trace->step = Sm8750GpuStepCxGdsc;\n",
                 "    trace->step = Sm8750GpuStepCxGdsc;\n    xuanyuan_gpu_trace_step(32);\n"),
                ("    trace->step = Sm8750GpuStepGpll0;\n",
                 "    trace->step = Sm8750GpuStepGpll0;\n    xuanyuan_gpu_trace_step(33);\n"),
                ("    trace->step = Sm8750GpuStepPll0;\n",
                 "    trace->step = Sm8750GpuStepPll0;\n    xuanyuan_gpu_trace_step(34);\n"),
                ("    trace->step = Sm8750GpuStepRcg;\n",
                 "    trace->step = Sm8750GpuStepRcg;\n    xuanyuan_gpu_trace_step(35);\n"),
                ("    trace->step = Sm8750GpuStepBranches;\n",
                 "    trace->step = Sm8750GpuStepBranches;\n    xuanyuan_gpu_trace_step(36);\n"),
                ("    trace->step = Sm8750GpuStepDone;\n",
                 "    trace->step = Sm8750GpuStepDone;\n    xuanyuan_gpu_trace_step(37);\n"),
            ]
            for _old, _new in _map:
                if _pwtext.count(_old) == 1:
                    _pwtext = _pwtext.replace(_old, _new, 1)
                else:
                    print("gpucc stage anchor miss:", _old.strip()[:50])
            _pw.write_text(_pwtext, newline="\n")
            print("overlay: GPUCC stage traces inserted", _pwtext.count("xuanyuan_gpu_trace_step") - 1)

    # GPUCC power-on stage tracing (bh-315).
    _pw = SRC / "platform/sm8750/Sm8750GpuPower.c"
    if _pw.exists():
        _pwtext = _pw.read_text()
        if "xuanyuan_gpu_trace_step" not in _pwtext:
            _pwtext = _pwtext.replace('#include "Sm8750GpuPower.h"',
                                      '#include "Sm8750GpuPower.h"\n'
                                      'extern void xuanyuan_gpu_trace_step(unsigned);', 1)
            _steps = [
                ("    if((e=io->rails(io->cookie,64,64)))return e;\n",
                 "    if((e=io->rails(io->cookie,64,64)))return e;\n"
                 "    xuanyuan_gpu_trace_step(30);\n"),
                ("    r->stage=2;\n", "    r->stage=2;\n    xuanyuan_gpu_trace_step(31);\n"),
                ("    r->stage=3;\n", "    r->stage=3;\n    xuanyuan_gpu_trace_step(32);\n"),
                ("    if((e=poll(&p,1,0x9094,1u<<31,1u<<31,2000)))return e;\n",
                 "    xuanyuan_gpu_trace_step(33);\n"
                 "    if((e=poll(&p,1,0x9094,1u<<31,1u<<31,2000)))return e;\n"
                 "    xuanyuan_gpu_trace_step(34);\n"),
                ("    r->stage=4;\n", "    r->stage=4;\n    xuanyuan_gpu_trace_step(35);\n"),
                ("    r->stage=5;\n", "    r->stage=5;\n    xuanyuan_gpu_trace_step(36);\n"),
                ("    r->stage=6;\n", "    r->stage=6;\n    xuanyuan_gpu_trace_step(37);\n"),
                ("    r->stage=7;r->ready=1;return 0;\n",
                 "    r->stage=7;r->ready=1;\n    xuanyuan_gpu_trace_step(38);\n    return 0;\n"),
            ]
            for _old, _new in _steps:
                if _pwtext.count(_old) == 1:
                    _pwtext = _pwtext.replace(_old, _new, 1)
                else:
                    print("gpucc trace anchor miss:", _old[:40])
            _pw.write_text(_pwtext, newline="\n")
            print("overlay: GPUCC stage traces inserted")


    # RPMH TCS gates (bh-290): transact() returns before the selected hardware step.
    _rpmh = SRC / "platform/sm8750/Sm8750Rpmh.c"
    _rt = _rpmh.read_text()
    if "xuanyuan_gpu_rpmh_gate" not in _rt:
        _rt = _rt.replace('#include "Sm8750Rpmh.h"',
                          '#include "Sm8750Rpmh.h"\n'
                          'extern int xuanyuan_gpu_rpmh_gate(unsigned);', 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepHardware;\n",
                          "    if (xuanyuan_gpu_rpmh_gate(1))\n        return Sm8750RpmhBusy;\n"
                          "    r->step = Sm8750RpmhStepHardware;\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepSelect;\n",
                          "    if (xuanyuan_gpu_rpmh_gate(2))\n        return Sm8750RpmhBusy;\n"
                          "    r->step = Sm8750RpmhStepSelect;\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepIrqMask;\n",
                          "    if (xuanyuan_gpu_rpmh_gate(3))\n        return Sm8750RpmhBusy;\n"
                          "    r->step = Sm8750RpmhStepIrqMask;\n", 1)
        _rt = _rt.replace("    r->step = Sm8750RpmhStepProgram;\n",
                          "    if (xuanyuan_gpu_rpmh_gate(4))\n        return Sm8750RpmhBusy;\n"
                          "    r->step = Sm8750RpmhStepProgram;\n", 1)
        _rt = _rt.replace("    if (!rc)\n        rc = wr_checked(c, base + l.wait, wait_mask);\n",
                          "    if (xuanyuan_gpu_rpmh_gate(5))\n        return Sm8750RpmhBusy;\n"
                          "    if (!rc)\n        rc = wr_checked(c, base + l.wait, wait_mask);\n", 1)
        _rt = _rt.replace("        r->step = Sm8750RpmhStepTrigger;\n",
                          "        if (xuanyuan_gpu_rpmh_gate(6))\n            return Sm8750RpmhBusy;\n"
                          "        r->step = Sm8750RpmhStepTrigger;\n", 1)
        _rt = _rt.replace("        r->step = Sm8750RpmhStepPoll;\n",
                          "        if (xuanyuan_gpu_rpmh_gate(7))\n            return Sm8750RpmhBusy;\n"
                          "        r->step = Sm8750RpmhStepPoll;\n", 1)
        _rpmh.write_text(_rt, newline="\n")
        print("overlay: RPMH gates inserted", _rt.count("xuanyuan_gpu_rpmh_gate") - 1)

    if os.environ.get("A830_RPMH_TRANSACT_STUB"):
        _rt2 = _rpmh.read_text()
        if "A830_RPMH_TRANSACT_STUB_APPLIED" not in _rt2:
            _rt2 = _rt2.replace("    Sm8750RpmhResult *r = c->result;\n",
                                "    Sm8750RpmhResult *r = c->result;\n"
                                "    /* A830_RPMH_TRANSACT_STUB_APPLIED */\n"
                                "    return Sm8750RpmhBusy;\n", 1)
            _rpmh.write_text(_rt2, newline="\n")
            print("overlay: transact() stubbed before first MMIO access")

    # RPMH TCS transaction markers (bh-289): step 1..6 inside transact().
    _rpmh = SRC / "platform/sm8750/Sm8750Rpmh.c"
    _rt = _rpmh.read_text()
    if "xuanyuan_gpu_rpmh_marker" not in _rt:
        _rt = _rt.replace('#include "Sm8750Rpmh.h"',
                          '#include "Sm8750Rpmh.h"\n'
                          'extern void xuanyuan_gpu_rpmh_marker(unsigned);', 1)
        _rt = _rt.replace('    r->step = Sm8750RpmhStepLock;\n',
                          '    xuanyuan_gpu_rpmh_marker(1);\n    r->step = Sm8750RpmhStepLock;\n', 1)
        _rt = _rt.replace('    r->step = Sm8750RpmhStepProgram;\n',
                          '    xuanyuan_gpu_rpmh_marker(2);\n    r->step = Sm8750RpmhStepProgram;\n', 1)
        _rt = _rt.replace('    if (!rc)\n        rc = wr_checked(c, base + l.wait, wait_mask);\n',
                          '    xuanyuan_gpu_rpmh_marker(3);\n'
                          '    if (!rc)\n        rc = wr_checked(c, base + l.wait, wait_mask);\n', 1)
        _rt = _rt.replace('        wr(c, base + l.control, Sm8750RpmhAmcEnable | Sm8750RpmhAmcTrigger);\n',
                          '        xuanyuan_gpu_rpmh_marker(4);\n'
                          '        wr(c, base + l.control, Sm8750RpmhAmcEnable | Sm8750RpmhAmcTrigger);\n', 1)
        _rt = _rt.replace('            r->polls = p + 1;\n',
                          '            r->polls = p + 1;\n'
                          '            xuanyuan_gpu_rpmh_marker(5 + (p == 0 ? 1 : 0));\n', 1)
        _rpmh.write_text(_rt, newline="\n")
        print("overlay: RPMH markers inserted", _rt.count("xuanyuan_gpu_rpmh_marker") - 1)
SMMU = V38 / "adreno-host-deps/smmu-legacy-src"
KITS = V38 / "adreno-compile-tree/kits"
SHIM = V38 / "adreno-compile-tree/build/adreno830/include/shim"
INPUTS = Path("/mnt/f/UniXNU/xuanyuan/work/v38-resume/xuanyuan-a830-inputs")
TREE = Path("/root/work/xuanyuan-24A446/out-xuanyuan/xuanyuan/ipados-27.0.1-24A446/xuanyuan_ipados27/tree")
NATIVE = Path("/mnt/f/UniXNU/xuanyuan/work/ipados-27.0.1-24A446/sm8750-boot/storage/kernel.storage-runtime-adapters-native.macho")
OUT = Path(os.environ.get("A830_LATE_DIR", "/tmp/a830-late"))
OUT.mkdir(parents=True, exist_ok=True)
GEN = OUT / "xuanyuan-gpu-inputs"
GEN.mkdir(exist_ok=True)

recipe = json.loads((TREE / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json")
                    .read_text().strip().rstrip(","))
compiler = recipe["arguments"][0]
includes = [SRC, SRC / "platform/sm8750", SMMU, KITS / "AdrenoPM4", KITS / "Sm8750Platform", SHIM, GEN]
if (SRC / "WifiNet.cpp").is_file():
    includes.append(TREE.parents[4] / "tmp/bh547-ath12k/Ath12kWifi/include")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(cmd, **kw):
    return subprocess.run([str(x) for x in cmd], capture_output=True, text=True, **kw)


def build_cxx(source, output):
    command = []
    values = iter(recipe["arguments"])
    for arg in values:
        if arg == recipe["file"]:
            command.append(str(source))
        elif arg in ("-o", "-MF", "-MT", "-MJ"):
            value = next(values)
            if arg == "-o":
                command.extend([arg, str(output)])
        elif arg == "-Xclang":
            value = next(values)
            if not value.startswith("-W"):
                command.extend([arg, value])
        elif not arg.startswith("-W"):
            command.append(arg)
    command += ["-Wno-unused-parameter", "-Wno-reorder-init-list",
                "-Wno-deprecated-enum-enum-conversion", "-Wno-unnecessary-virtual-specifier",
                "-Wno-c99-designator", "-Wno-missing-designated-field-initializers",
                "-Wno-deprecated-volatile", "-Wno-error"]
    for directory in includes:
        command.extend(["-I", str(directory)])
    return run(command, cwd=recipe["directory"])


C_SKIP = {"-std=gnu++2b", "-fno-rtti", "-fno-c++-static-destructors", "-fc++-static-destructors=none",
          "-fno-use-cxa-atexit", "-fencode-extended-block-signature", "-fblocks",
          "-fno-implicit-modules", "-fskip-odr-check-in-gmf", "-fsized-deallocation",
          "-fno-exceptions", "-fvisibility-inlines-hidden-static-local-var"}


def build_c(source, output):
    command = []
    values = iter(recipe["arguments"])
    while True:
        try:
            arg = next(values)
        except StopIteration:
            break
        if arg == recipe["file"]:
            command.extend(["-x", "c", str(source)])
        elif arg in ("-o", "-MF", "-MT", "-MJ"):
            value = next(values)
            if arg == "-o":
                command.extend([arg, str(output)])
        elif arg == "-Xclang":
            value = next(values)
            if not value.startswith("-W"):
                command.extend([arg, value])
        elif arg in C_SKIP:
            continue
        elif not arg.startswith("-W"):
            command.append(arg)
    command += ["-Wno-unused-parameter", "-Wno-deprecated-enum-enum-conversion"]
    for directory in includes:
        command.extend(["-I", str(directory)])
    return run(command, cwd=recipe["directory"])


def late_treat(obj, out):
    """Rename __DATA,__mod_init_func to __mod_init_funx and mark __GLOBAL__sub_I_* symbols global."""
    data = bytearray(Path(obj).read_bytes())
    magic, cpu, sub, ftype, ncmds, sizeofcmds, flags, _ = struct.unpack_from("<8I", data, 0)
    pos = 32
    renamed = []
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, pos)
        if cmd == 0x19:  # LC_SEGMENT_64
            segname = data[pos + 8:pos + 24].split(b"\x00", 1)[0]
            fileoff = struct.unpack_from("<Q", data, pos + 40)[0]
            nsects = struct.unpack_from("<I", data, pos + 64)[0]
            for k in range(nsects):
                so = pos + 72 + k * 80
                sect = data[so:so + 16].split(b"\x00", 1)[0]
                seg = data[so + 16:so + 32].split(b"\x00", 1)[0]
                if seg == b"__DATA" and sect == b"__mod_init_func":
                    data[so:so + 16] = b"__mod_init_funx" + b"\x00" * (16 - len(b"__mod_init_funx"))
                    renamed.append(sect.decode())
        elif cmd == 0x2:  # LC_SYMTAB
            symoff, nsyms, stroff, strsize = struct.unpack_from("<IIII", data, pos + 8)
            for k in range(nsyms):
                no = symoff + k * 16
                strx, ntype, nsect, ndesc, nvalue = struct.unpack_from("<IBBHQ", data, no)
                name = bytes(data[stroff + strx:data.index(b"\x00", stroff + strx)]).decode("latin1", "replace")
                if name.startswith("__GLOBAL__sub_I_") and not (ntype & 0x01):
                    data[no + 4] = ntype | 0x01  # N_EXT
                    renamed.append(name)
        pos += cmdsize
    Path(out).write_bytes(bytes(data))
    return renamed


# 1. board inputs
if not (GEN / "XuanyuanGpuFirmware.S").exists():
    r = run([sys.executable, str(INPUTS / "prepare-xuanyuan-gpu-inputs.py"), "--out", str(GEN)], cwd=str(INPUTS))
    if r.returncode != 0:
        sys.exit("prepare inputs failed: " + (r.stdout + r.stderr)[-1500:])

# 2. objects
host_only = {"NativeAdrenoClient.cpp", "NativeAdrenoBoard.cpp"}
skip_extra = set(os.environ.get("A830_SKIP_SOURCES", "NativeAdrenoPublish.cpp,NativeAdrenoAccelerator.cpp,NativeAdrenoUserClient.cpp").split(","))
host_only |= skip_extra
driver_objs, kit_objs, failures, late_objs = [], [], [], []
for source in sorted(SRC.glob("*.cpp")):
    if source.name in host_only:
        continue
    obj = OUT / (source.stem + ".o")
    r = build_cxx(source, obj)
    if r.returncode != 0:
        failures.append((source.name, [l for l in (r.stdout + r.stderr).splitlines() if "error:" in l][:2]))
    else:
        driver_objs.append(obj)
for src_dir in (SMMU, KITS / "AdrenoPM4", SRC / "platform/sm8750"):
    for source in sorted(src_dir.glob("*.c")):
        if source.stem.startswith("test_"):
            continue
        if (os.environ.get("BH547_TRANSLATED_DMA") == "1" and src_dir == SMMU and
                source.stem.startswith("ArmSmmu4K")):
            # The storage runtime links the same objects before GPU adapters.
            continue
        obj = OUT / (source.stem + ".kit.o")
        r = build_c(source, obj)
        if r.returncode != 0:
            failures.append((source.name, [l for l in (r.stdout + r.stderr).splitlines() if "error:" in l][:2]))
        else:
            kit_objs.append(obj)
fw_obj = OUT / "XuanyuanGpuFirmware.o"
r = run([compiler, "-c", "--target=arm64e-apple-ios27.0", str(GEN / "XuanyuanGpuFirmware.S"), "-o", str(fw_obj)])
if r.returncode == 0:
    kit_objs.append(fw_obj)
else:
    failures.append(("XuanyuanGpuFirmware.S", [r.stderr[-300:]]))
print(f"objects: driver={len(driver_objs)} kit={len(kit_objs)} failures={len(failures)}")
for name, errs in failures:
    print(" FAIL", name, errs)

# 3. late treatment (and move GPU writable data into __KLDDATA, whose collection
# placement is allocated dynamically by the 24A446 layout instead of the fixed __DATA slot)
import importlib.util as _ilu
_reloc_spec = _ilu.spec_from_file_location(
    "relocate_data", "/mnt/c/Users/chiron/Documents/Codex/2026-11-21/15-ultra-xuanyuan-unixnu-24a446-c/work/bh227/relocate-data-to-klddata.py")
_reloc = _ilu.module_from_spec(_reloc_spec)
_reloc_spec.loader.exec_module(_reloc)
_moved = 0
_skip_reloc_stems = set(os.environ.get("A830_SKIP_RELOC", "Sm8750Rpmh,Sm8750GpuPower").split(","))
for _obj in driver_objs + kit_objs:
    if _obj.stem.split(".")[0] in _skip_reloc_stems:
        continue
    _moved += _reloc.relocate(_obj)
print("relocated __DATA->__KLDDATA sections:", _moved)
for obj in driver_objs:
    if b"__mod_init_func" in Path(obj).read_bytes():
        late = OUT / (obj.stem + ".late.o")
        changed = late_treat(obj, late)
        late_objs.append(late)
        print(f"late: {obj.name} -> renamed {changed}")
    else:
        late_objs.append(obj)

# 4. IOAcceleratorES bindings
fixture = json.loads((TREE / "scripts/data/ioaccelerator-base-abi-24A446.json").read_text())
slide = int(fixture["collection_slide"], 16)
mangled = "__ZN15IOAcceleratorES"
bindings = {
    f"{mangled}C2EPK11OSMetaClass": int(fixture["protected_compatible_constructor_aliases"][0], 16) + slide,
    f"{mangled}D2Ev": int(fixture["nondeleting_destructor"], 16) + slide,
    f"{mangled}10gMetaClassE": int(fixture["metaclass"], 16) + slide,
}
text, addresses = ".text\n.p2align 2\n", ""
for name, addr in sorted(bindings.items()):
    if name.endswith("gMetaClassE"):
        addresses += f".globl {name}\n.set {name}, {addr:#x}\n"
    else:
        addresses += f".globl {name}.original\n.set {name}.original, {addr:#x}\n"
        text += f".globl {name}\n{name}:\n bti c\n b {name}.original\n"
(OUT / "original-stubs.S").write_text(text)
(OUT / "original-addresses.S").write_text(addresses)
binding_objs = []
for asm, obj in ((OUT / "original-stubs.S", OUT / "original-stubs.o"),
                 (OUT / "original-addresses.S", OUT / "original-addresses.o")):
    r = run([compiler, "-c", "--target=arm64e-apple-ios27.0", str(asm), "-o", str(obj)])
    if r.returncode != 0:
        sys.exit("binding assembly failed: " + (r.stdout + r.stderr)[-800:])
    binding_objs.append(obj)

# 5. archive + audit
archive = OUT / "libAdreno830.late.a"
if archive.exists():
    archive.unlink()
members = late_objs + kit_objs + binding_objs
subprocess.run(["llvm-ar", "rcs", str(archive)] + [str(m) for m in members], check=True)
print(f"archive: {len(members)} objects, {archive.stat().st_size} bytes")
nm = run(["llvm-nm", str(archive)]).stdout
defined, undefined = set(), set()
for line in nm.splitlines():
    parts = line.split()
    if len(parts) == 2 and parts[0] == "U":
        undefined.add(parts[1])
    elif len(parts) == 3 and parts[1] != "U":
        defined.add(parts[2])
external = sorted(undefined - defined)
kern = run(["llvm-nm", str(NATIVE)]).stdout
kernel_syms = {line.split()[2] for line in kern.splitlines()
               if len(line.split()) == 3 and line.split()[2].startswith("_")}
missing = [s for s in external if s not in kernel_syms]
report = dict(archive_sha256=sha(archive), archive_bytes=archive.stat().st_size,
              objects=len(members), driver_objects=len(late_objs), kit_objects=len(kit_objs),
              bindings={n: hex(a) for n, a in bindings.items()}, collection_slide=hex(slide),
              external_undefined=len(external), missing_in_kernel=missing,
              failures=[name for name, _ in failures])
(OUT / "build-report.json").write_text(json.dumps(report, indent=1) + "\n")
print(f"external undefined: {len(external)}  missing-in-kernel: {len(missing)}")
for s in missing:
    print("  missing:", s)

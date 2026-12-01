#!/usr/bin/env python3
"""Add descriptor details to a failed render pipeline's existing NSError."""

import argparse
from pathlib import Path


def instrument(source: str) -> str:
    anchor = '  static std::atomic<int> told{0};\n  if(told.fetch_add(1)<64)NBLOG(@"native-metal: render pipeline refused: %@",why);'
    if source.count(anchor) != 1:
        raise ValueError('The expected render-pipeline failure path is unavailable')
    details = '''  NBFunction *fragment=(NBFunction *)d.fragmentFunction;
  if(fragment) {
   NSMutableString *diagnostic=[NSMutableString stringWithFormat:@"%@ | src %@",why,fragment.sourceName];
   for(unsigned i=0;i<3;++i) {
    MTLRenderPipelineColorAttachmentDescriptor *a=d.colorAttachments[i];
    [diagnostic appendFormat:@" c%u=%lu/m%lu/b%d",i,(unsigned long)a.pixelFormat,(unsigned long)a.writeMask,a.blendingEnabled];
   }
   const std::string constants=fragment.constantsText;
   for(const char *key:{"fc_dest_index:","fc_dest_count:","fc_blend_function:","fc_destination_function:",
        "fc_texture_function:","fc_generic:","fc_framebuffer_fetch:","fc_attachment_count:",
        "fc_has_attachment_0:","fc_has_attachment_1:","fc_has_attachment_2:",
        "fc_memoryless_index0:","fc_memoryless_index1:"}) {
    size_t begin=constants.find(key);
    if(begin!=std::string::npos) {
     const size_t end=constants.find(' ',begin);
     [diagnostic appendFormat:@" %s",constants.substr(begin,end==std::string::npos?end:end-begin).c_str()];
    }
   }
   why=diagnostic;
  }
'''
    return source.replace(anchor, details + anchor, 1)


def select_memoryless_support(source: str) -> str:
    anchor = '        exceptiondiag::start();'
    if source.count(anchor) != 1:
        raise ValueError('The expected Metal device initialization path is unavailable')
    opt_out = '''        // QuartzCore reads this setting after opening the Metal device for its context.
        if (!strcmp(getprogname(), "backboardd") && bootArgSet("ca-memoryless=0"))
            setenv("CA_ENABLE_MEMORYLESS", "0", 1);
'''
    return source.replace(anchor, opt_out + anchor, 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--plugin', action='store_true')
    args = parser.parse_args()
    patch = select_memoryless_support if args.plugin else instrument
    args.output.write_text(patch(args.source.read_text()))


if __name__ == '__main__':
    main()

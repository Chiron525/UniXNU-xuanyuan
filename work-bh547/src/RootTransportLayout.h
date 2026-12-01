// SPDX-License-Identifier: BSD-2-Clause-Patent
enum : uint32_t {
  kUcdOffset = 4096,
  kRspOffset = 512,
  kPrdtOffset = 1024,
  kDataOffset = 8192,
  kDataDefault = 131072,
  kDataMax = 245760,
  kDmaBytes = kDataOffset + kDataMax,
};

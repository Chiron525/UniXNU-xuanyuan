
// Snapshot the render producer's submitted and completed work on the A830 ring.
// The recovery path advances the ring fence past abandoned jobs. The generation
// lets the display drop those frames instead of treating them as finished.
static unsigned gPresentationGeneration;

extern "C" int xuanyuan_a830_present_fences(uint32_t out[3])
{
    const unsigned generation = __atomic_load_n(&gPresentationGeneration, __ATOMIC_ACQUIRE);
    out[2] = generation;
    if (lost())
        return -1;
    if (!g.published || !g.ring || recovering())
        return 0;
    const auto *memptrs = g.ring->memptrs();
    if (!memptrs)
        return 0;
    const uint32_t submitted = g.ring->lastSubmitted();
    const uint32_t completed = __atomic_load_n(&memptrs[1], __ATOMIC_ACQUIRE);
    if (recovering() || generation != __atomic_load_n(&gPresentationGeneration, __ATOMIC_ACQUIRE))
        return 0;
    out[0] = submitted;
    out[1] = completed;
    return 1;
}

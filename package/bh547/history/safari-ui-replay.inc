constexpr unsigned UiSafariHomeBlock = UiScrollShotBlock + UiShotStride;
constexpr unsigned UiSafariShotBlock = UiSafariHomeBlock + UiEighthShotStride;
static_assert(UiSafariShotBlock + UiEighthShotStride <= UiStackBase + 2u * UiStackStride,
    "Safari screenshots must fit after the scrolling screenshot");

static bool xy_ui_safari_icon(unsigned &x, unsigned &y)
{
    const auto *pixels = xy_ui_scanout_pixels();
    if (!pixels)
        return false;

    const auto red = [](uint32_t rgb) {
        const unsigned r = rgb >> 16 & 255u, g = rgb >> 8 & 255u, b = rgb & 255u;
        return r >= 180u && r >= g + 75u && r >= b + 60u;
    };
    const auto blue = [](uint32_t rgb) {
        const unsigned r = rgb >> 16 & 255u, g = rgb >> 8 & 255u, b = rgb & 255u;
        return b >= 175u && b >= r + 70u && g >= r + 40u;
    };
    const auto white = [](uint32_t rgb) {
        const int r = rgb >> 16 & 255u, g = rgb >> 8 & 255u, b = rgb & 255u;
        return r >= 205 && g >= 205 && b >= 205 && r - b < 30 && b - r < 30;
    };
    // Find the compass needle, then the blue dial and white rim around it.
    constexpr int sizes[] = {136, 152, 120, 168, 104, 88};
    for (int row = 145; row <= 3120; row += 5) {
        for (int col = 80; col <= 1370; col += 5) {
            if (!red(pixels[row * 1440 + col]))
                continue;
            for (int size : sizes) {
                const int cx = col - size / 6, cy = row + size / 6;
                const auto sample = [pixels, cx, cy, size](int dx, int dy) {
                    return pixels[(cy + dy * size / 100) * 1440 + cx + dx * size / 100];
                };
                if (cx < size / 2 || cx + size / 2 >= 1440 || cy + size / 2 >= 3200)
                    continue;
                if (blue(sample(-27, -17)) && blue(sample(27, 17)) &&
                    blue(sample(-27, 3)) && blue(sample(27, -3)) &&
                    blue(sample(0, -27)) && blue(sample(0, 27)) &&
                    white(sample(-46, 0)) && white(sample(46, 0)) &&
                    (white(sample(0, -46)) || white(sample(0, 46))) &&
                    (red(sample(10, -10)) || red(sample(21, -21)))) {
                    x = unsigned(cx);
                    y = unsigned(cy);
                    return true;
                }
            }
        }
    }
    return false;
}

static void xy_ui_verify_safari()
{
    IOSleep(1300);
    xy_ui_capture_at(8u, UiSafariHomeBlock, "verify-safari-home");
    unsigned x = 0, y = 0;
    if (!xy_ui_safari_icon(x, y)) {
        kprintf("XGPU XUI Safari icon unavailable on the home screen\n");
        return;
    }
    if (xy_ui_touch("verify-open-safari", x, y, y)) {
        IOSleep(9500);
        xy_ui_capture_at(8u, UiSafariShotBlock, "verify-safari");
    }
}

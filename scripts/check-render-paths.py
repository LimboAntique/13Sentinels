"""Run the actual M1 presentation branches on the host, recording Vulkan calls."""
import argparse
import subprocess
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('checkout', type=Path)
parser.add_argument('ndk', type=Path)
args = parser.parse_args()
android = args.checkout / 'nxnative/dm/android'
present = (android / 'gfx_vk_present.c').read_text().split('static void present_window(vkimg_t *im, const int crop[4], double period, uint64_t ticket) {')[1]
blit = present[present.index('    int cx = crop'):present.index('    VkImageLayout lay')]
overlay = present[present.index('    int external = dm_external_active()'):present.index('   // without dynamic rendering')]
front = (android / 'front_android.c').read_text()
visibility = front[front.index('int dm_overlay_visible(void) {'):front.index('int dm_overlay_layout(void) {')]
harness = r"""
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <assert.h>
#include <math.h>
#include <stdatomic.h>
#include <stdio.h>

static VkExtent2D g_sext;
static struct Image { int w, h; VkImage img; VkImageLayout layout; } input;
static int phase, clears, x, y, w, h;
static void clear(const VkClearColorValue *c) {
    assert(phase == 0 && c->float32[0] == 0 && c->float32[1] == 0 && c->float32[2] == 0 && c->float32[3] == 1);
    phase = 1; clears++;
}
static void order(VkPipelineStageFlags from, VkPipelineStageFlags to, const VkMemoryBarrier *b) {
    assert(phase == 1 && from == VK_PIPELINE_STAGE_TRANSFER_BIT && to == from);
    assert(b->srcAccessMask == VK_ACCESS_TRANSFER_WRITE_BIT && b->dstAccessMask == b->srcAccessMask);
    phase = 2;
}
static void copy(const VkImageBlit *b) {
    assert(phase == 0 || phase == 2);
    phase = 3;
    x = b->dstOffsets[0].x; y = b->dstOffsets[0].y;
    w = b->dstOffsets[1].x - x; h = b->dstOffsets[1].y - y;
}
#define vkCmdClearColorImage(cb, tgt, layout, color, n, range) ((void)(range), clear(color))
#define vkCmdPipelineBarrier(cb, from, to, flags, n, b, ...) order(from, to, b)
#define vkCmdBlitImage(cb, src, sl, tgt, tl, n, b, filter) copy(b)
#define barrier(...) ((void)0)
#define vk_pic_set(...) ((void)0)
#define vk_window_bottom_up() 0
static void present_rect(struct Image *im, const int *crop) {
""" + blit + r"""
}
static void rect(int iw, int ih, const int *crop, unsigned ow, unsigned oh,
                 int ex, int ey, int ew, int eh, int expected_clears) {
    input.w = iw; input.h = ih; g_sext = (VkExtent2D){ow, oh}; phase = clears = 0;
    present_rect(&input, crop);
    assert(phase == 3 && clears == expected_clears && x == ex && y == ey && w == ew && h == eh);
}
static atomic_int g_set_overlay, g_overlay, g_menu_btn;
""" + visibility + r"""
static int second_screen, menu_state, show_fps, preparations;
static struct { int has_dynrender; } V;
#define dm_external_active() second_screen
#define dm_menu_state() menu_state
#define dm_overlay_fps() show_fps
#define overlay_ready(...) (++preparations)
#define ov_fb(...) 1
static int render_overlay(void) {
""" + overlay + r"""
        return 1;
    }
    return 0;
}
static void ui(int pad, int button, int panel, int fps, int external, int expected) {
    g_set_overlay = pad; g_overlay = 1; g_menu_btn = button;
    menu_state = panel; show_fps = fps; second_screen = external;
    for (int dynamic = 0; dynamic <= 1; dynamic++) {
        preparations = 0; V.has_dynrender = dynamic;
        assert(render_overlay() == expected && preparations == expected);
    }
}
int main(void) {
    rect(1920,1080,NULL,1920,1080,0,0,1920,1080,0);
    rect(1280,720,NULL,1920,1080,0,0,1920,1080,0);
    rect(1920,1080,NULL,2400,1080,240,0,1920,1080,1);
    rect(1920,1080,NULL,1920,1200,0,60,1920,1080,1);
    rect(1920,1080,NULL,1921,1080,0,0,1920,1080,1);
    rect(1920,1080,NULL,1920,1081,0,0,1920,1080,1);
    int wide[4] = {80,60,1280,720}, square[4] = {80,60,720,720};
    rect(1600,1200,wide,1920,1080,0,0,1920,1080,0);
    rect(1600,1200,square,1920,1080,420,0,1080,1080,1);
    puts("8/8 rectangle cases: exact, scaled, side bars, top/bottom bars, one pixel on either axis, two source crops");
    ui(0,0,-1,0,0,0); ui(0,1,-1,0,0,1); ui(1,0,-1,0,0,1);
    ui(0,0,0,0,0,1); ui(0,0,1<<16,0,0,1); ui(0,0,1<<17,0,0,1); ui(0,0,1<<18,0,0,1);
    ui(0,0,-1,1,0,1); ui(1,1,0,0,1,0); ui(1,1,-1,1,1,1);
    puts("10/10 overlay states on both dynamic and framebuffer paths: hidden, button, pad, pause, text, editor, save, FPS, second screen without/with FPS");
}
"""
include = next(args.ndk.glob('toolchains/llvm/prebuilt/*/sysroot/usr/include')).resolve()
with tempfile.TemporaryDirectory() as tmp:
    temp = Path(tmp)
    for folder in ('vulkan', 'vk_video'):
        (temp / folder).symlink_to(include / folder, target_is_directory=True)
    (temp / 'present.c').write_text(harness)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', str(temp),
                    str(temp / 'present.c'), '-lm', '-o', str(temp / 'present')], check=True)
    subprocess.run([str(temp / 'present')], check=True)

#include "w.h"
int w_items(float room, float width)
{
    if (room > (float)W_MOST + 0.5f)
        return W_MOST;
    return width > 1.0f && room > 0.0f ? (int)(room / width) : 0;
}
#define SHELF(at) \
    if (width > 1.0f && room[at] > 0.0f && room[at] < (float)W_MOST) \
        items[at] = (int)(room[at] / width);
#define SHELVES \
    SHELF(0) SHELF(1) SHELF(2) SHELF(3) SHELF(4) SHELF(5) SHELF(6) SHELF(7) \
    SHELF(8) SHELF(9) SHELF(10) SHELF(11) SHELF(12) SHELF(13) SHELF(14) SHELF(15)
void w_rack_a(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_b(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_c(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_d(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_e(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_f(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_g(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_h(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_i(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }
void w_rack_j(int items[W_SHELVES], const float room[W_SHELVES], float width) { SHELVES }

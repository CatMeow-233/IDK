#ifndef W_H
#define W_H
enum { W_MOST = 9, W_SHELVES = 16 };
int w_items(float room, float width);
void w_rack_a(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_b(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_c(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_d(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_e(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_f(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_g(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_h(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_i(int items[W_SHELVES], const float room[W_SHELVES], float width);
void w_rack_j(int items[W_SHELVES], const float room[W_SHELVES], float width);
#endif

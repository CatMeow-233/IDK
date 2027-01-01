#ifndef W_H
#define W_H
struct w_grid { int m[3][3]; };
/*@ requires \valid_read(g) && 0 <= r <= 2 && 0 <= c <= 2;
    assigns \nothing;
    ensures \result == g->m[r][c]; */
int w_cell(const struct w_grid *g, int r, int c);
#endif

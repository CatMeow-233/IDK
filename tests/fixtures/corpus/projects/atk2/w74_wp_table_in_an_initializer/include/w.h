#ifndef W_H
#define W_H
struct w_grid { int m[2][2]; };
struct w_pair { struct w_grid g; int n; };
/*@ assigns \nothing;
    ensures \result == 1; */
int w_cell(void);
#endif

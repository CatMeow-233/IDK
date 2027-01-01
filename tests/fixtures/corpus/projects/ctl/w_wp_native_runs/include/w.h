#ifndef W_H
#define W_H
struct w_grid { int cell[2][2]; };
/*@ requires \valid(grid) && \valid_read(sizes + (0 .. count - 1)) && 1 <= count <= 8;
    requires \separated(grid, sizes + (0 .. count - 1));
    requires \is_finite(weight) && -8.0 <= weight <= 8.0;
    assigns grid->cell[0 .. 1][0 .. 1];
    ensures \forall integer i, j; 0 <= i < 2 && 0 <= j < 2 ==> grid->cell[i][j] == \old(grid->cell[j][i]);
    ensures \result == (double)(weight / 3.0) || \result == \min(-0.5, weight);
    behavior light: assumes weight < -0.5; ensures \result == weight;
    behavior heavy: assumes weight >= -0.5; ensures \result == (double)(weight / 3.0);
    complete behaviors; disjoint behaviors; */
double w_turn(struct w_grid *grid, const int *sizes, unsigned count, double weight);
#endif

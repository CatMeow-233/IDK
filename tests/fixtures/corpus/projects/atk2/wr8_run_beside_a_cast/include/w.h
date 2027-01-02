#ifndef W_H
#define W_H
/*@ requires 0 < count && (unsigned)count <= cap;
    requires (cap + 1) * size <= 18446744073709551615;
    requires \valid_read(rows);
    assigns \nothing;
    ensures 0 < \result;
    ensures rows[0] == \old(rows[0]); */
int w_rows(int *const *rows, int count, unsigned cap, unsigned long size);
#endif

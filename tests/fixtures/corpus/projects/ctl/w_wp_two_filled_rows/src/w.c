#include "w.h"
/*@ requires \valid_read(row + (0 .. 2));
    requires -100 <= row[0] <= 100 && -100 <= row[1] <= 100 && -100 <= row[2] <= 100;
    assigns \nothing;
    ensures \result == row[0] + row[1] + row[2]; */
static int sum(const int *row)
{
    return row[0] + row[1] + row[2];
}
int w_second(const int *a)
{
    int t[2][3], i;
    /*@ loop invariant 0 <= i <= 3;
        loop invariant \forall integer k; 0 <= k < i ==> t[0][k] == a[k] && t[1][k] == a[k + 3];
        loop assigns i, t[0][0 .. 2], t[1][0 .. 2];
        loop variant 3 - i; */
    for (i = 0; i < 3; i++) {
        t[0][i] = a[i];
        t[1][i] = a[i + 3];
    }
    return sum(t[1]);
}

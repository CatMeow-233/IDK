#include "w.h"
/*@ requires 0 <= n <= 3 && 0 <= x <= 100 && \valid(row + (0 .. n - 1));
    assigns row[0 .. n - 1];
    ensures \forall integer k; 0 <= k < n ==> row[k] == x; */
static void fill(int *row, int n, int x)
{
    int i;
    /*@ loop invariant 0 <= i <= n && \forall integer k; 0 <= k < i ==> row[k] == x;
        loop assigns i, row[0 .. n - 1];
        loop variant n - i; */
    for (i = 0; i < n; i++)
        row[i] = x;
}
/*@ requires \valid_read(row + (0 .. 2)) && \forall integer k; 0 <= k < 3 ==> 0 <= row[k] <= 100;
    assigns \nothing;
    ensures \result == row[0] + row[1] + row[2]; */
static int sum(const int *row)
{
    return row[0] + row[1] + row[2];
}
int w_sum(int x)
{
    int m[2][3], i;
    /*@ loop invariant 0 <= i <= 2 && \forall integer r, k; 0 <= r < i && 0 <= k < 3 ==> m[r][k] == x;
        loop assigns i, m[0 .. 1][0 .. 2];
        loop variant 2 - i; */
    for (i = 0; i < 2; i++)
        fill(m[i], 3, x);
    return sum(m[0]) + sum(m[1]);
}

#include "w.h"
int w_lane(int a, int b)
{
    __attribute__((vector_size(16))) int first = {1, a, 3, 4}, second = {5, b, 7, 8};
    return (first + second)[1];
}

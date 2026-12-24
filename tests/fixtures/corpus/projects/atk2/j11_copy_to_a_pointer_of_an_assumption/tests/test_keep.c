#include "keep.h"
int main(void)
{
    int a[3] = {9, 9, 9};
    return keeps(a, a + 2, 1) != 1;
}

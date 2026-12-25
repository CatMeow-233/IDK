#include "w.h"
int main(void)
{
    struct w_complex z = {2, 0};
    w_square(&z);
    return z.re == 4 && z.im == 0 ? 0 : 1;
}

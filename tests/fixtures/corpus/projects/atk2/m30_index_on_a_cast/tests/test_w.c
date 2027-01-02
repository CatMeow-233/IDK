#include "w.h"
int main(void)
{
    struct w_frame frame = {{1, 2, 3}, 4};
    return w_clear(&frame, 1) != 0;
}

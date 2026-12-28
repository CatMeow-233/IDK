#include "w.h"
int main(void)
{
    struct mixer mixer = {{0}, 0};
    return mixer_set(&mixer, 3, 7) != 1;
}

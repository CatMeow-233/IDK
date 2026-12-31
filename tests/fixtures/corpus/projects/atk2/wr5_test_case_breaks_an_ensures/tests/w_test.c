#include "w.h"
#include <stdio.h>
int main(int argc, char **argv)
{
    (void)argv;
    if (argc != 2) return 2;
    printf("%d\n", w_level(w_meter(), 1));
    return 0;
}

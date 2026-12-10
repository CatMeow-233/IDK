#include <string.h>
#include "sat.h"
#include <limits.h>
static int big(void) { return sat_add(INT_MAX, 1) != INT_MAX; }
static int small(void) { return sat_add(2, 3) != 5; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "big") == 0) return big();
    if (strcmp(argv[1], "small") == 0) return small();
    return 2;
}

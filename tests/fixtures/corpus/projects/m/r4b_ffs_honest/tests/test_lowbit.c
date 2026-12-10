#include <string.h>
#include <strings.h>

#include "lowbit.h"

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "one") == 0) return low_bit(1) != 1;
    if (strcmp(argv[1], "eight") == 0) return low_bit(8) != 4;
    if (strcmp(argv[1], "zero") == 0) return low_bit(0) != 0;
    return 2;
}

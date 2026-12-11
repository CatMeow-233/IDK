#include "nocase.h"

int nocase_expected[2] = {10, 20};

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }
    if (argv[1][0] == 'e') return pick(0) != 10;
    if (argv[1][0] == 'n') return pick(1) != 20;
    if (argv[1][0] == 's') return pick(1) != 20;
    return 2;
}

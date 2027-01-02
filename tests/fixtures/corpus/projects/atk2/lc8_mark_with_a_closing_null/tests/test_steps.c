#include <string.h>
#include "steps.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        struct tally t;
        return walk(&t, 3) != 3 || t.skipped != 0;
    }
    return 2;
}

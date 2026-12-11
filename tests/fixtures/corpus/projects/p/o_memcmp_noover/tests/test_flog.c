#include <string.h>
#include "flog.h"
static int differs(int got, int want) { return memcmp(&got, &want, sizeof got) != 0; }
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return differs(flog2(1u), 0);
    if (argv[1][0] == 'b') return differs(flog2(8u), 3);
    return 2;
}

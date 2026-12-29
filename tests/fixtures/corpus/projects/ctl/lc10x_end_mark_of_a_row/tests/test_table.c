#include <string.h>
#include "table.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        struct table t;
        return fill_rows(&t, 2, 3) != 2 || t.last[1] != 1;
    }
    return 2;
}

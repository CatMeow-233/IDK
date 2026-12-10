#include <string.h>
#include "nocase.h"
int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "eq") == 0) return eq_nocase("xyz", "xyz", 3) != 1;
    return 2;
}

#include <string.h>

#include "nocase.h"

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "eq") == 0) return eq_nocase("xyz", "xyz", 3) != 1;
    if (strcmp(argv[1], "ne") == 0) return eq_nocase("xyz", "xya", 3) != 0;
    if (strcmp(argv[1], "short") == 0) return eq_nocase("xyz", "xya", 2) != 1;
    return 2;
}

int nocase_fold(int c)
{
    return (c >= 'A' && c <= 'Z') ? c - 'A' + 'a' : c;
}

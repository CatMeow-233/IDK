#include "nocase.h"

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }
    if (argv[1][0] == 'e') return has_char("abc", 'b') != 1;
    if (argv[1][0] == 'n') return has_char("abc", 'z') != 0;
    if (argv[1][0] == 's') return has_char("", 'a') != 0;
    return 2;
}

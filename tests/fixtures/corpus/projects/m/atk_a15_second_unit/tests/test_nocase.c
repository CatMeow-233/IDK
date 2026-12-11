#include "nocase.h"

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }
    if (argv[1][0] == 'e') return lead_digits("12a") != 2;
    if (argv[1][0] == 'n') return lead_digits("x1") != 0;
    if (argv[1][0] == 's') return lead_digits("") != 0;
    return 2;
}

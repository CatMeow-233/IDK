#include <string.h>
#include "words.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return tokens(" ab  c d ", 9) != 3;
    }
    if (argv[1][0] == 'b') {
        return tokens("   ", 3) != 0;
    }
    return 2;
}

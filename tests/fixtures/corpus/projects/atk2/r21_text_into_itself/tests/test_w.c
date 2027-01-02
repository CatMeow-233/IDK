#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    char word[8] = "a";
    return w_repeat(word, sizeof word) < 0;
}

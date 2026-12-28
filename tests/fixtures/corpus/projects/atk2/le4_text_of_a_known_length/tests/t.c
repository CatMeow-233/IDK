#include "m.h"
int main(void)
{
    char text[3] = "ab";
    put_mark(text, 3, 1, 5);
    return text[1] != '#' || text[0] != 'a';
}

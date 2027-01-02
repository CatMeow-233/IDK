#include "m.h"

int main(void)
{
    char text[4] = "abc";
    put_marks(text, 1);
    return text[1] != '-' || text[2] != 'c';
}

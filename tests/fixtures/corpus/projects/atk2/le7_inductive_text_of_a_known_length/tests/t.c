#include "m.h"
int main(void)
{
    char text[] = "a b c";
    mark_spaces(text, 5);
    return text[1] != '_' || text[2] != 'b';
}

#include "w.h"
#include <string.h>
int main(void)
{
    struct w_note second = {NULL, "milk"}, first = {&second, "sixteen"};
    w_write(&first, "tea", 4);
    return w_find(&first, "tea") == &first && w_find(&first, "milk") == &second && w_find(&first, "jam") == NULL ? 0 : 1;
}

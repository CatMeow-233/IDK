#include "w.h"
int main(void)
{
    struct w_page page = {1, "abc", NULL};
    w_clear(&page, 1);
    return w_blank(&page) == 1 ? 0 : 1;
}

#include "w.h"
int main(void)
{
    struct w_setting width = {"width", 80, NULL};
    return w_set(&width, "width", "72") == 0 && width.value == 72 && w_set(&width, "depth", "7") == -2 ? 0 : 1;
}

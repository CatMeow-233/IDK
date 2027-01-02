#include "w.h"
int main(void)
{
    struct w_label label = {"one", 0};
    return w_print(&label) == 1 && w_print(NULL) == -1 ? 0 : 1;
}

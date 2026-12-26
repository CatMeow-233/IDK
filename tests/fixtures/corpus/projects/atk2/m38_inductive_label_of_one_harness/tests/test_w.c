#include "w.h"
int main(void)
{
    int marks[4] = {1, 2, 3, 4};
    struct w_view view = {"label"};
    return w_show(&view, marks, 2) != 2 || marks[1] != 0;
}

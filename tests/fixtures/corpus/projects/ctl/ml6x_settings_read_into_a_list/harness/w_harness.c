#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_setting depth = {"depth", 3, NULL};
    struct w_setting width = {"", 80, &depth};
    char text[3] = {nondet_char(), nondet_char(), '\0'};
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 7);
    w_name(&width, "widthin", length);
    int result = w_set(&width, "depth", text);
    LEANC_REACH("set");
    assert(result == (text[0] < '0' || text[0] > '9' ? -1 : 0));
    assert(result == 0 || depth.value == 3);
    assert(result != 0 || text[1] != '7' || depth.value % 10 == 7);
    assert(width.value == 80 && w_set(&width, "high", "7") == -2);
    return 0;
}

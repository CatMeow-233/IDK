#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static const char name[] = "sum";
    unsigned key = nondet_uint();
    union w_view view = {name};
    view.low *= !((key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    struct w_label label = {view.text, 0}, other = {name, 0};
    int prints = w_print(nondet_bool() ? &label : &other);
    LEANC_REACH("printed");
    assert(prints == 1 && w_print(NULL) == -1);
    return 0;
}

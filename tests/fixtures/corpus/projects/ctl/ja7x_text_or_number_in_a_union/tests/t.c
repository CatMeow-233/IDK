#include "json.h"
int main(void)
{
    struct value *a = value_array(), *b = value_array(); int bad;
    value_append(b, value_number(2)); value_append(b, value_string("x"));
    value_append(a, b); value_append(a, value_string("last"));
    bad = value_count(a) != 5 || value_append(a->as.items->as.items, NULL) != -1;
    value_free(a);
    return bad;
}

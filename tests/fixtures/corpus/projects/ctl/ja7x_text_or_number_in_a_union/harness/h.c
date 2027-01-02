#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "json.h"
int main(void)
{
    struct value *v = nondet_bool() ? value_number(1.5) : value_string("id");
    LEANC_REACH("built");
    if (v != NULL && v->type == JSON_STRING)
        assert(strlen(v->as.string) == 2);
    value_free(v);
    return 0;
}

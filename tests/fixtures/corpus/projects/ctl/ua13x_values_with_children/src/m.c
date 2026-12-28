#include "m.h"
size_t json_depth(const struct json *json)
{
    size_t deepest = 0;
    if (json->kind != JSON_ARRAY)
        return 0;
    for (size_t i = 0; i < json->as.array.count; i++) {
        size_t depth = json_depth(&json->as.array.items[i]);
        if (depth > deepest)
            deepest = depth;
    }
    return deepest + 1;
}

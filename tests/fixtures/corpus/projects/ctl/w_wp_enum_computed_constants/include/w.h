#ifndef W_H
#define W_H
enum w_flag { W_READ = 1 << 0, W_WRITE = 1 << 1, W_EXECUTE = 1 << 2, W_ALL = W_READ | W_WRITE | W_EXECUTE };
enum w_key { W_FIRST = 10, W_LAST = W_FIRST + 7, W_KEYS = W_LAST - W_FIRST + 1 };
enum w_mode { W_OFF, W_SLOW, W_FAST, W_DEFAULT = W_SLOW };
enum { W_NOTHING = (int)W_OFF - (int)W_SLOW, W_ROOM = W_KEYS * sizeof(int) };
/*@ assigns \nothing;
    ensures W_FIRST <= key <= W_LAST ==> 0 <= \result <= W_ALL;
    ensures key > W_LAST ==> \result == W_NOTHING; */
int w_allowed(unsigned flags, enum w_key key, enum w_mode mode);
#endif

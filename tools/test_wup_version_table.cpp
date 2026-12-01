#include "../port/wiiu/version_table.h"
#include <cassert>
int main() {
 using namespace wiiu::versions;
 constexpr uint64_t base=0x000500001D7D0545ULL;
 Bytes db(table_size);
 const uint8_t header[]={'M','P','H','T',0,0,0,32,0,0,0,16,0,0,0,48,0,0,255,255,0,0,0,4};
 memcpy(db.data(),header,sizeof header);
 auto set_row=[&](size_t offset,uint64_t id,unsigned version){
  for(unsigned i=0;i<8;++i) db[offset+i]=(id>>(56-8*i))&255;
  db[offset+10]=db[offset+11]=255;
  db[offset+13]=version;
 };
 set_row(32,base,20);
 set_row(48,base|update_bit,21);
 set_row(64,0x0005000e1d7e0545ULL,21);
 std::vector<Edit> edits;
 assert(plan(db,{{base,0}},edits));
 assert(edits.size()==2);
 assert(edits[0].offset==44 && edits[0].before==20 && edits[0].after==0);
 assert(edits[1].offset==60 && edits[1].before==21 && edits[1].after==0);
 set_row(80,base,20);
 assert(!plan(db,{{base,0}},edits) && edits.empty());
}

[['R10','岩茶礼袋',84,12,[[11,13,4,9,0],[5,9,4,5,0]]],['T20','山野随行杯',21,6,[[48,4,3,6,0],[2,7,4,8,6]]],['M30','手作挂耳包',4,8,[[7,10,2,6,0],[20,5,2,4,0]]]].each do |sku,title,qty,pack,rows|
 bin=Bin.find_or_create_by!(sku:sku){|x|x.product=title;x.available=qty;x.pack=pack}
 rows.each_with_index do |v,i|
  Shelf.find_or_create_by!(shop:%w[EAST WEST][i],bin:bin) do |s|
    s.stock,s.daily,s.days,s.reserve,s.inbound=v
  end
 end
end

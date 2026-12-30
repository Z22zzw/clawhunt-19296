class DeskController < ApplicationController
 def index
  @rows=filtered.to_a
  @moves=Transfer.includes(shelf: :bin).order(id: :desc).limit(20)
 end
 def filtered
  q=Shelf.joins(:bin).includes(:bin).order('shelves.shop','bins.sku')
  q=q.where(shop:params[:shop]) if params[:shop].present?
  q=q.where(bins:{sku:params[:sku]}) if params[:sku].present?
  q
 end
 def data
  render json:filtered.map(&:snapshot)
 end
 
end
